"""Role listing, relevance toggle, and user notes endpoints."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException

from .. import db
from ..models import RolePatch, RoleOut, RolesResponse

router = APIRouter(prefix="/api", tags=["roles"])


@router.get("/roles", response_model=RolesResponse)
def read_roles(
    category: Literal["all", "engineering", "non_engineering"] = "all",
    show_hidden: bool = False,
    sort: Literal["rank_desc", "posted_desc"] = "rank_desc",
    target_only: bool = True,
) -> RolesResponse:
    rows = db.list_roles(category, show_hidden, sort, target_only)
    return RolesResponse(
        roles=[RoleOut(**row) for row in rows],
        counts=db.role_counts(target_only),
    )


@router.patch("/roles/{role_id}", response_model=RoleOut)
def edit_role(role_id: int, payload: RolePatch) -> RoleOut:
    row = db.patch_role(role_id, payload.is_relevant, payload.notes)
    if row is None:
        raise HTTPException(status_code=404, detail="Role not found.")
    return RoleOut(**row)
