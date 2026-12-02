"""Learnt synthetic texture classification from fixed-format 8 by 8 scans."""
from sklearn.ensemble import RandomForestClassifier

from core.errors import DomainError
from domain.texture import patches
from domain.training import LABELS

MIN_REFERENCES_PER_LABEL = 4
FOREST_SEED = 441


def build_model(examples):
    """Fit one forest on the shared texture archive.

    A direction pair must be judged by the same training run, so both shots
    call :func:`predict` on the model returned here instead of refitting.
    """
    if any(sum(row["pattern"] == label for row in examples) < MIN_REFERENCES_PER_LABEL
           for label in LABELS):
        raise DomainError(409, "Forest requires four synthetic references of each texture")
    dataset = [list(patches(example["grid"]).values()) for example in examples]
    model = RandomForestClassifier(
        n_estimators=80, max_depth=5, random_state=FOREST_SEED, n_jobs=1,
    )
    model.fit(dataset, [row["pattern"] for row in examples])
    return model


def predict(model, target):
    probe = patches(target)
    scores = model.predict_proba([list(probe.values())])[0]
    best = int(scores.argmax())
    confidence = round(float(scores[best]), 7)
    label = str(model.classes_[best]) if confidence >= 0.60 else "uncertain"
    return label, confidence, probe


def classify(examples, target):
    model = build_model(examples)
    return predict(model, target)
