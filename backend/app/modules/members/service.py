import io
from pathlib import Path

from PIL import Image
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError, ValidationError
from app.core.logging import get_logger
from app.core.storage import AVATAR_DIR, AvatarStorageError, get_avatar_store
from app.modules.members.models import Member
from app.modules.members.schemas import MemberCreate, MemberUpdate
from app.modules.notes.models import Note
from app.modules.tasks.models import Task

AVATAR_MAX_SIZE = 256

logger = get_logger(__name__)

__all__ = ["AVATAR_DIR"]


async def get_member(db: AsyncSession, member_id: int) -> Member:
    result = await db.execute(select(Member).where(Member.id == member_id))
    member = result.scalar_one_or_none()
    if not member:
        raise NotFoundError("Member", member_id)
    return member


async def get_all_members(db: AsyncSession) -> list[Member]:
    result = await db.execute(select(Member).order_by(Member.name))
    return list(result.scalars().all())


async def create_member(db: AsyncSession, data: MemberCreate) -> Member:
    existing = await db.execute(select(Member).where(Member.name == data.name))
    if existing.scalar_one_or_none():
        raise ValidationError("Member with this name already exists")

    member = Member(name=data.name, colour=data.colour)
    db.add(member)
    await db.flush()
    await db.refresh(member)
    return member


async def update_member(db: AsyncSession, member_id: int, data: MemberUpdate) -> Member:
    member = await get_member(db, member_id)

    if data.name != member.name:
        existing = await db.execute(select(Member).where(Member.name == data.name))
        if existing.scalar_one_or_none():
            raise ValidationError("Member with this name already exists")

    member.name = data.name
    member.colour = data.colour
    await db.flush()
    await db.refresh(member)
    return member


async def delete_member(db: AsyncSession, member_id: int) -> None:
    member = await get_member(db, member_id)

    await db.execute(update(Task).where(Task.assigned_to == member_id).values(assigned_to=None))
    await db.execute(update(Note).where(Note.author_id == member_id).values(author_id=None))

    try:
        await delete_avatar(db, member)
    except AvatarStorageError:
        # Do not block removing a member on a storage hiccup; the object is orphaned.
        logger.warning("Could not delete avatar object for member %s", member_id)
    await db.delete(member)


def avatar_key_for(member_id: int) -> str:
    return f"{member_id}.jpg"


def get_avatar_path(member_id: int) -> Path:
    """Filesystem location in local mode (the key doubles as the file name)."""
    return AVATAR_DIR / avatar_key_for(member_id)


def avatar_exists(member_id: int) -> bool:
    return get_avatar_path(member_id).is_file()


def _to_jpeg(file_data: bytes) -> bytes:
    try:
        img = Image.open(io.BytesIO(file_data))
        img = img.convert("RGB")
    except Exception as exc:
        raise ValidationError("File is not a readable image") from exc

    width, height = img.size
    side = min(width, height)
    left = (width - side) // 2
    top = (height - side) // 2
    img = img.crop((left, top, left + side, top + side))

    if side > AVATAR_MAX_SIZE:
        img = img.resize((AVATAR_MAX_SIZE, AVATAR_MAX_SIZE), Image.LANCZOS)

    out = io.BytesIO()
    img.save(out, "JPEG", quality=85)
    return out.getvalue()


async def save_avatar(db: AsyncSession, member: Member, file_data: bytes) -> str:
    store = get_avatar_store()
    key = avatar_key_for(member.id)
    await store.save(key, _to_jpeg(file_data))
    member.avatar_key = key
    await db.flush()
    return member.avatar_url or ""


async def load_avatar(member: Member) -> bytes | None:
    if not member.avatar_key:
        return None
    return await get_avatar_store().load(member.avatar_key)


async def delete_avatar(db: AsyncSession, member: Member) -> None:
    if not member.avatar_key:
        return
    await get_avatar_store().delete(member.avatar_key)
    member.avatar_key = None
    await db.flush()
