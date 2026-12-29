"""One category decision per anonymous Phase 2.1 appliance group, with frozen group thresholds.

Command line: python -m phase3.group_identification   (calibrates and writes GROUP_SETTINGS_PATH once)

Decision rule
-------------
1. Every usable signature of the group is classified. Unusable ones are left out and listed with their reason.
2. The class scores are averaged over the ON signatures and over the OFF signatures. The group score of a class
   is the mean of these two, or that of the only direction available (one_direction_only).
3. In this order: no usable signature -> Unknown; highest group score below the threshold -> Unknown;
   ON and OFF have different top categories -> Uncertain; otherwise that category.
Equal scores are resolved in alphabetical order of the categories, as in phase3.unknown.
KNN and Random Forest are separate identifiers with their own thresholds; their scores are never combined.
A score is a share of model votes, not the probability that the category is correct.

Threshold calibration (submetered recordings only)
--------------------------------------------------
Every training row is scored by a model fitted without its house (the inner house folds of the training rows).
Stand-ins for groups: the early signature of a recording takes the place of an ON signature (load just switched
on), the late one that of an OFF signature (load running before the switch-off).
- two directions: one stand-in per recording with both signatures;
- one direction: every single signature.
A threshold rejects at most FALSE_REJECTION_BUDGET of the stand-ins as Unknown. Every inferred unit weighs 1,
shared equally by its recordings and then by the stand-ins of a recording. Uncertain results are not part of the
budget. Categories of a single house are left out, because they are not known when their house is held out.

Limitation: early and late come from one recording of one appliance running alone, so they resemble each other
more than the ON and OFF signatures of a real group. The budget is not guaranteed for real groups. Several
signatures of one direction cannot be reproduced; such groups use the same thresholds.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
import sklearn

from phase2_1.grouping import appliance_groups

from .models import INNER_FOLDS, INNER_SEED, CategoryModel, multi_house_categories, tune
from .signatures import FEATURES, Signature
from .training_data import house_folds, load_table, training_rows
from .unknown import FALSE_REJECTION_BUDGET, SETTINGS_PATH, TABLE_PATH, UNKNOWN, _sha256, threshold_for

UNCERTAIN = "Uncertain"
ONE, TWO = "one_direction", "two_directions"
DIRECTIONS = ("ON", "OFF")
STAND_IN = {"early": "ON", "late": "OFF"}
KINDS = ("rf", "knn")
DECIMALS = 9  # scores are rounded so that floating-point noise cannot decide a tie or a threshold
GROUP_SETTINGS_PATH = Path(__file__).with_name("group_settings.json")

NO_EVIDENCE = "no evidence: no usable signature"
INSUFFICIENT = "insufficient evidence: group score below the threshold"
CONFLICT = "conflicting evidence: ON and OFF have different top categories"
AGREE = "ON and OFF agree"
ONE_ONLY = "one direction only"


def decide_group(scores: np.ndarray, directions, classes: np.ndarray, thresholds: dict[str, float]) -> dict:
    """Decision from the class scores (one row per usable signature) and their directions (ON or OFF)."""
    directions = np.asarray(directions, dtype=object)
    if len(scores) != len(directions) or not set(directions) <= set(DIRECTIONS):
        raise ValueError("every signature needs a direction, ON or OFF")
    mean = {d: np.asarray(scores)[directions == d].mean(axis=0).round(DECIMALS) for d in DIRECTIONS if (directions == d).any()}
    out = dict(decision=UNKNOWN, reason=NO_EVIDENCE, group_score=np.nan, threshold=np.nan, one_direction_only=len(mean) == 1,
               on_category=None, on_score=np.nan, off_category=None, off_score=np.nan, directions_agree=None)
    if not mean:
        return out
    for d, values in mean.items():
        out[f"{d.lower()}_category"], out[f"{d.lower()}_score"] = str(classes[values.argmax()]), float(values.max())
    top = [out[f"{d.lower()}_category"] for d in mean]
    out["group_score"] = float(np.mean(list(mean.values()), axis=0).round(DECIMALS).max())
    out["threshold"] = thresholds[ONE if len(mean) == 1 else TWO]
    if len(mean) == 2:
        out["directions_agree"] = top[0] == top[1]
    if out["group_score"] < out["threshold"]:
        return out | dict(reason=INSUFFICIENT)
    if out["directions_agree"] is False:
        return out | dict(decision=UNCERTAIN, reason=CONFLICT)
    return out | dict(decision=top[0], reason=AGREE if len(mean) == 2 else ONE_ONLY)


@dataclass(frozen=True)
class GroupResult:
    appliance_id: str  # as assigned by Phase 2.1
    grouping_confidence: str  # of Phase 2.1; independent of the scores below
    decision: str  # a category, Unknown or Uncertain
    reason: str
    group_score: float  # highest mean vote share, not a probability of being correct
    threshold: float
    one_direction_only: bool
    on_category: str | None
    on_score: float
    off_category: str | None
    off_score: float
    directions_agree: bool | None  # None unless both directions are available
    usable_signatures: int
    unusable_signatures: int
    unusable_reasons: tuple[str, ...]  # "event N: reason"
    evidence: pd.DataFrame  # one row per event of the group: direction, usability, own top category, class scores


class GroupIdentifier:
    """One frozen classifier ("rf" or "knn") of Model "A" or "B" with its group thresholds."""

    def __init__(self, model: str, kind: str, settings_path=None, table_path=None):
        table_path = table_path or TABLE_PATH
        settings = json.loads(Path(settings_path or GROUP_SETTINGS_PATH).read_text(encoding="utf-8"))
        if settings["training_table_sha256"] != _sha256(table_path):
            raise ValueError("the training table differs from the one used to freeze the models")
        if settings["scikit_learn"] != sklearn.__version__:
            raise ValueError(f"the models were frozen with scikit-learn {settings['scikit_learn']}")
        chosen = settings["models"][model][kind]
        self.thresholds = {c: chosen["calibration"][c]["threshold"] for c in (ONE, TWO)}
        self.model = CategoryModel(kind, chosen["features"], chosen["params"], training_rows(load_table(table_path), model),
                                   trees=settings["trees"])

    def identify(self, grouped: pd.DataFrame, signatures: list[Signature]) -> list[GroupResult]:
        """One result per appliance group, in Phase 2.1 order. Unassigned events are not classified.

        grouped: output of phase2_1.grouping.group_events; signatures: event_signatures of the same rows.
        Neither is modified.
        """
        if len(grouped) != len(signatures):
            raise ValueError("one signature per listed event is required")
        return [self._identify_one(app, confidence, rows, [signatures[k] for k in rows.index])
                for app, confidence, rows in appliance_groups(grouped.reset_index(drop=True))]

    def _identify_one(self, app: str, confidence: str, rows: pd.DataFrame, signatures: list[Signature]) -> GroupResult:
        classes, usable = self.model.classes, np.array([s.usable for s in signatures])
        scores = np.full((len(rows), len(classes)), np.nan)
        if usable.any():
            features = pd.DataFrame([s.features for s in signatures if s.usable], columns=FEATURES)
            scores[usable] = self.model.predict_proba(features)
        evidence = pd.DataFrame(dict(event_no=rows["event_no"].to_numpy(), direction=rows["event"].to_numpy(), usable=usable,
                                     notes=["; ".join(s.reasons) for s in signatures],
                                     category=[str(classes[s.argmax()]) if ok else None for s, ok in zip(scores, usable)]))
        evidence = pd.concat([evidence, pd.DataFrame(scores, columns=classes).add_prefix("score:")], axis=1)
        decided = decide_group(scores[usable], rows["event"].to_numpy()[usable], classes, self.thresholds)
        unusable = evidence[~usable]
        return GroupResult(appliance_id=app, grouping_confidence=confidence, usable_signatures=int(usable.sum()),
                           unusable_signatures=len(unusable), evidence=evidence, **decided,
                           unusable_reasons=tuple(f"event {n}: {why}" for n, why in zip(unusable["event_no"], unusable["notes"])))


def held_out_scores(kind: str, features: str, params: dict, rows: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    """(class scores of every training row from a model fitted without its house, classes)."""
    classes = np.array(sorted(rows["category"].unique()))
    scores = np.zeros((len(rows), len(classes)))  # a category that a fold did not train on keeps score 0
    for train, test in house_folds(rows, INNER_FOLDS, INNER_SEED):
        model = CategoryModel(kind, features, params, rows.iloc[train])
        scores[np.ix_(test, np.searchsorted(classes, model.classes))] = model.predict_proba(rows.iloc[test])
    return scores, classes


def stand_ins(rows: pd.DataFrame, scores: np.ndarray, classes: np.ndarray, thresholds: dict[str, float]) -> pd.DataFrame:
    """The stand-in groups of submetered rows, decided by the group rule."""
    out = []
    directions = rows["state"].map(STAND_IN).to_numpy()
    identity = rows[["recording_id", "inferred_unit_id", "house", "category"]].to_dict("records")
    for _, at in rows.reset_index(drop=True).groupby("recording_id").indices.items():
        if len(at) > 2 or len(set(directions[at])) != len(at):
            raise ValueError("a recording has at most one early and one late signature")
        for configuration, members in [(ONE, [k]) for k in at] + ([(TWO, at)] if len(at) == 2 else []):
            out.append(dict(identity[at[0]], configuration=configuration, **decide_group(scores[members], directions[members], classes, thresholds)))
    return pd.DataFrame(out)


def stand_in_weights(groups: pd.DataFrame) -> np.ndarray:
    """Weight 1 per inferred unit, shared equally by its recordings and then by the stand-ins of each recording."""
    recordings = groups.groupby("inferred_unit_id")["recording_id"].transform("nunique")
    return (1 / (recordings * groups.groupby("recording_id")["recording_id"].transform("size"))).to_numpy(dtype=float)


def calibrate_groups(kind: str, features: str, params: dict, rows: pd.DataFrame, budget: float = FALSE_REJECTION_BUDGET) -> dict:
    """{configuration: threshold, counts and achieved rejection} from training rows only."""
    scores, classes = held_out_scores(kind, features, params, rows)
    known = rows["category"].isin(multi_house_categories(rows)).to_numpy()
    groups = stand_ins(rows[known], scores[known], classes, {ONE: 0.0, TWO: 0.0})
    result = {}
    for configuration in (ONE, TWO):
        g = groups[groups["configuration"] == configuration]
        score, weights = g["group_score"].to_numpy(), stand_in_weights(g)
        threshold = threshold_for(score, weights, budget)
        accepted = g["directions_agree"].ne(False).to_numpy()
        result[configuration] = dict(
            threshold=threshold, stand_ins=len(g), recordings=int(g["recording_id"].nunique()), inferred_units=int(g["inferred_unit_id"].nunique()),
            houses=int(g["house"].nunique()), categories=int(g["category"].nunique()),
            unknown_share=float((score < threshold).mean()), unknown_share_unit_weighted=float(np.average(score < threshold, weights=weights)),
            uncertain_share=float(((score >= threshold) & ~accepted).mean()))
    return result


def main() -> None:
    if GROUP_SETTINGS_PATH.exists():
        raise FileExistsError(f"{GROUP_SETTINGS_PATH} exists; the settings are frozen")
    frozen = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))  # Checkpoint 4: model types, features and RF parameters
    if frozen["training_table_sha256"] != _sha256(TABLE_PATH) or frozen["scikit_learn"] != sklearn.__version__:
        raise ValueError("the training table or scikit-learn differs from the Checkpoint 4 settings")
    table, models = load_table(TABLE_PATH), {}
    for name, chosen in frozen["models"].items():
        rows, features = training_rows(table, name), chosen["features"]
        models[name] = {}
        for kind in KINDS:  # KNN parameters were not stored before: they come from the Checkpoint 3 tuning procedure
            params = chosen["params"] if kind == chosen["kind"] else tune(kind, features, rows)
            models[name][kind] = dict(features=features, params=params, calibration=calibrate_groups(kind, features, params, rows))
    settings = dict(models=models, trees=frozen["trees"], false_rejection_budget=FALSE_REJECTION_BUDGET,
                    training_table_sha256=frozen["training_table_sha256"], checkpoint4_settings_sha256=_sha256(SETTINGS_PATH),
                    scikit_learn=sklearn.__version__)
    GROUP_SETTINGS_PATH.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(settings, indent=2))


if __name__ == "__main__":
    main()
