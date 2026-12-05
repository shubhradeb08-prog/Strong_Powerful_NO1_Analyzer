"""Routes for the AI bridge: prompts, pasted answers, comparison, accepting the chosen values."""
from __future__ import annotations

from typing import Callable, Optional

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from .. import ai_bridge as br
from ..domain.models import ConfidenceTier, DocumentResult, ExtractedField
from ..forms.apply import apply_field_value
from ..forms.fields import KNOWN_LABELS


class AnswerIn(BaseModel):
    ai: str = Field(min_length=1, max_length=40)
    text: str = Field(min_length=1, max_length=br.MAX_ANSWER_CHARS)


class AcceptIn(BaseModel):
    values: dict[str, str]


def register(app: FastAPI, get_doc: Callable[[str], DocumentResult], storage) -> None:
    def answers(res: DocumentResult) -> list[dict]:
        return list(res.metadata.get("ai_answers") or [])

    @app.get("/ai-bridge/sites")
    def sites():
        return {"sites": [{"id": k, **v} for k, v in br.AIS.items()]}

    @app.get("/documents/{document_id}/ai-bridge")
    def bridge(document_id: str, ai: Optional[str] = None):
        res = get_doc(document_id)
        if ai is not None and ai not in br.AIS:
            raise HTTPException(400, "unknown AI")
        return {"prompt": br.build_prompt(res, ai or "claude"), "id_card": br.is_id_card(res),
                "sites": [{"id": k, **v} for k, v in br.AIS.items()], **br.compare(res, answers(res))}

    @app.post("/documents/{document_id}/ai-bridge/answers")
    def add_answer(document_id: str, body: AnswerIn):
        res = get_doc(document_id)
        have = answers(res)
        if len(have) >= br.MAX_ANSWERS:
            raise HTTPException(400, f"at most {br.MAX_ANSWERS} answers; remove one first")
        a = br.new_answer(body.ai, body.text, br.wanted_keys(res))
        if not any(a["fields"].values()) and not a.get("text"):
            raise HTTPException(400, {"code": "nothing_found",
                                      "message": "No values were found in that answer. Paste the whole answer "
                                                 "the AI gave (the part in { } is enough)."})
        res.metadata["ai_answers"] = have + [a]
        storage.save_result(res)
        return {"added": a["id"], **br.compare(res, res.metadata["ai_answers"])}

    @app.delete("/documents/{document_id}/ai-bridge/answers/{answer_id}")
    def remove_answer(document_id: str, answer_id: str):
        res = get_doc(document_id)
        have = answers(res)
        left = [a for a in have if a.get("id") != answer_id]
        if len(left) == len(have):
            raise HTTPException(404, "answer not found")
        res.metadata["ai_answers"] = left
        storage.save_result(res)
        return br.compare(res, left)

    @app.post("/documents/{document_id}/ai-bridge/accept")
    def accept(document_id: str, body: AcceptIn):
        """Sets the values the person accepted. Fields not found by the app are added, marked as from the
        AI answers and accepted by the person."""
        res = get_doc(document_id)
        names = ", ".join(sorted({a.get("ai_name", "") for a in answers(res)})) or "AI answers"
        done = []
        for key, value in body.values.items():
            new = " ".join((value or "").split())[:300]
            if not new or key not in KNOWN_LABELS:
                continue
            f = next((x for x in res.fields if x.key == key), None)
            if f is None:
                f = ExtractedField(id=f"ai-{key}", page_index=0, label=KNOWN_LABELS[key][0], key=key,
                                   tier=ConfidenceTier.HIGH)
                res.fields.append(f)
            if f.value == new and f.human_verified:
                continue
            apply_field_value(res, f, new, note=f"Field {f.label}, from {names}")
            f.warnings.append(f"Value compared across {names}; accepted by you.")
            done.append(key)
        if done:
            storage.save_result(res)
        return {"updated": done, **br.compare(res, answers(res))}
