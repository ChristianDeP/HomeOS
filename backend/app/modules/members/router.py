from fastapi import APIRouter, Depends, UploadFile
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.exceptions import NotFoundError, ValidationError
from app.modules.members import service
from app.modules.members.schemas import MemberCreate, MemberResponse, MemberUpdate

router = APIRouter(prefix="/members", tags=["members"])

ALLOWED_TYPES = {"image/jpeg", "image/png", "image/webp"}
MAX_FILE_SIZE = 5 * 1024 * 1024


def _to_response(member) -> dict:
    return MemberResponse.model_validate(member).model_dump()


@router.get("")
async def list_members(db: AsyncSession = Depends(get_db)):
    members = await service.get_all_members(db)
    return [_to_response(m) for m in members]


@router.post("", status_code=201)
async def create_member(data: MemberCreate, db: AsyncSession = Depends(get_db)):
    member = await service.create_member(db, data)
    return _to_response(member)


@router.put("/{member_id}")
async def update_member(member_id: int, data: MemberUpdate, db: AsyncSession = Depends(get_db)):
    member = await service.update_member(db, member_id, data)
    return _to_response(member)


@router.delete("/{member_id}")
async def delete_member(member_id: int, db: AsyncSession = Depends(get_db)):
    await service.delete_member(db, member_id)
    return {"message": "Member deleted"}


@router.post("/{member_id}/avatar")
async def upload_avatar(member_id: int, file: UploadFile, db: AsyncSession = Depends(get_db)):
    member = await service.get_member(db, member_id)

    if file.content_type not in ALLOWED_TYPES:
        raise ValidationError("File must be JPEG, PNG, or WebP")

    file_data = await file.read()
    if len(file_data) > MAX_FILE_SIZE:
        raise ValidationError("File must be under 5MB")

    avatar_url = await service.save_avatar(db, member, file_data)
    return {"avatar_url": avatar_url}


@router.get("/{member_id}/avatar")
async def get_avatar(member_id: int, db: AsyncSession = Depends(get_db)):
    member = await service.get_member(db, member_id)
    data = await service.load_avatar(member)
    if data is None:
        raise NotFoundError("Avatar", member_id)
    return Response(
        content=data,
        media_type="image/jpeg",
        headers={"Cache-Control": "private, max-age=300"},
    )


@router.delete("/{member_id}/avatar")
async def delete_avatar(member_id: int, db: AsyncSession = Depends(get_db)):
    member = await service.get_member(db, member_id)
    await service.delete_avatar(db, member)
    return {"message": "Avatar deleted"}
