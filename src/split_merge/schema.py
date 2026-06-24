"""Strict JSON envelope every subagent must emit.

The shape is enforced at the merge boundary with Pydantic v2. A subagent
that emits malformed JSON, missing keys, or impossible line ranges raises
ValidationError before its work is mixed into the merged change-log.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator


class FileEdit(BaseModel):
    """One edited file inside a SubagentReport."""

    path: str = Field(..., min_length=1)
    line_start: int = Field(..., ge=1)
    line_end: int = Field(..., ge=1)
    sha256_after: str = Field(..., pattern=r"^[0-9a-f]{64}$")

    @model_validator(mode="after")
    def _line_range_ordered(self) -> "FileEdit":
        if self.line_end < self.line_start:
            raise ValueError(
                f"line_end ({self.line_end}) < line_start ({self.line_start}) "
                f"for {self.path}"
            )
        return self

    @field_validator("path")
    @classmethod
    def _path_relative(cls, value: str) -> str:
        if value.startswith("/") or value.startswith("~"):
            raise ValueError(f"path must be relative, got {value!r}")
        return value


class SubagentReport(BaseModel):
    """The single JSON envelope a subagent emits when it finishes."""

    subagent_id: str = Field(..., min_length=1)
    status: Literal["ok", "partial", "failed"]
    edits: list[FileEdit] = Field(default_factory=list)
    notes: str = ""
    elapsed_seconds: float = Field(..., ge=0.0)

    @model_validator(mode="after")
    def _consistency(self) -> "SubagentReport":
        if self.status == "ok" and not self.edits:
            raise ValueError(
                f"subagent {self.subagent_id!r} reported status=ok with zero edits"
            )
        if self.status == "failed" and self.edits:
            raise ValueError(
                f"subagent {self.subagent_id!r} reported status=failed but emitted "
                f"{len(self.edits)} edits — edits must be empty on failure"
            )
        return self

    def touched_paths(self) -> frozenset[str]:
        """Set of file paths this subagent claims to have touched."""
        return frozenset(edit.path for edit in self.edits)
