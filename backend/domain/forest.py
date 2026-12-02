"""Learnt synthetic texture classification from fixed-format 8 by 8 scans."""
from sklearn.ensemble import RandomForestClassifier

from core.errors import DomainError
from domain.texture import patches
from domain.training import LABELS


def classify(examples, target):
    if any(sum(row["pattern"] == label for row in examples) < 4 for label in LABELS):
        raise DomainError(409, "Forest requires four synthetic references of each texture")
    probe = patches(target)
    dataset = [list(patches(example["grid"]).values()) for example in examples]
    model = RandomForestClassifier(n_estimators=80, max_depth=5, random_state=441, n_jobs=1)
    model.fit(dataset, [row["pattern"] for row in examples])
    scores = model.predict_proba([list(probe.values())])[0]
    best = int(scores.argmax())
    confidence = round(float(scores[best]), 7)
    return str(model.classes_[best]) if confidence >= 0.60 else "uncertain", confidence, probe
