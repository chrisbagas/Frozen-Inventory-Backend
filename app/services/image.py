"""
Image processing and Supabase Storage upload service.

Pipeline:
    1. Validate file type (jpeg / png / webp only)
    2. Validate file size (max 5 MB)
    3. Resize to 800×800, maintain aspect ratio, pad with white using Pillow
    4. Convert to WebP (quality=85)
    5. Upload to Supabase Storage bucket "product-images"
    6. Return the public URL
"""
from __future__ import annotations

import io
from uuid import uuid4

from fastapi import HTTPException, UploadFile, status
from PIL import Image
from supabase import Client

ALLOWED_CONTENT_TYPES = {"image/jpeg", "image/png", "image/webp"}
MAX_FILE_SIZE = 5 * 1024 * 1024  # 5 MB
CANVAS_SIZE = 800
BUCKET = "product-images"


async def process_and_upload_image(
    file: UploadFile,
    product_id: str,
    supabase: Client,
) -> str:
    """
    Validate, resize, and upload a product image.

    Returns the public URL of the uploaded image.
    """
    # ── 1. Validate content type ───────────────────────────────────────────────
    content_type = file.content_type or ""
    if content_type not in ALLOWED_CONTENT_TYPES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                f"Invalid image type '{content_type}'. "
                "Allowed types: image/jpeg, image/png, image/webp"
            ),
        )

    # ── 2. Read and validate size ──────────────────────────────────────────────
    contents = await file.read()
    if len(contents) > MAX_FILE_SIZE:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Image too large. Maximum allowed size is 5 MB.",
        )

    # ── 3. Process with Pillow ─────────────────────────────────────────────────
    try:
        img = Image.open(io.BytesIO(contents))
        img = img.convert("RGB")
        img.thumbnail((CANVAS_SIZE, CANVAS_SIZE), Image.LANCZOS)

        canvas = Image.new("RGB", (CANVAS_SIZE, CANVAS_SIZE), (255, 255, 255))
        offset = (
            (CANVAS_SIZE - img.width) // 2,
            (CANVAS_SIZE - img.height) // 2,
        )
        canvas.paste(img, offset)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Could not process image: {exc}",
        ) from exc

    # ── 4. Encode as WebP ──────────────────────────────────────────────────────
    buffer = io.BytesIO()
    canvas.save(buffer, format="WEBP", quality=85)
    buffer.seek(0)
    webp_bytes = buffer.read()

    # ── 5. Upload to Supabase Storage ─────────────────────────────────────────
    filename = f"{product_id}/{uuid4()}.webp"
    try:
        supabase.storage.from_(BUCKET).upload(
            path=filename,
            file=webp_bytes,
            file_options={"content-type": "image/webp"},
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to upload image to storage: {exc}",
        ) from exc

    # ── 6. Return public URL ───────────────────────────────────────────────────
    public_url: str = supabase.storage.from_(BUCKET).get_public_url(filename)
    return public_url
