from typing import Annotated

from fastapi import APIRouter, Depends, File, Path, UploadFile, status

from app.api.dependencies import get_import_service
from app.api.responses import build_error_responses
from app.schemas.dto.import_data import (
    ImportBatchUploadResponse,
    ImportMappingRequest,
    ImportMappingResponse,
)
from app.services.import_service import MAX_CSV_FILE_SIZE_BYTES, ImportService

router = APIRouter(prefix="/imports", tags=["imports"])

ImportServiceDep = Annotated[ImportService, Depends(get_import_service)]
BatchIdPath = Annotated[int, Path(gt=0, description="Идентификатор пакета импорта")]


@router.post(
    "/upload",
    response_model=ImportBatchUploadResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Загрузить CSV-файл для импорта операций",
)
def upload_csv(
    file: Annotated[UploadFile, File(description="CSV-файл в кодировке UTF-8 или UTF-8-SIG")],
    service: ImportServiceDep,
) -> ImportBatchUploadResponse:
    file.file.seek(0)
    content = file.file.read(MAX_CSV_FILE_SIZE_BYTES + 1)
    return service.upload_csv(
        filename=file.filename,
        content_type=file.content_type,
        content=content,
    )


@router.post(
    "/{batch_id}/mapping",
    response_model=ImportMappingResponse,
    responses=build_error_responses(404),
    summary="Сохранить сопоставление колонок и справочников для импорта CSV",
)
def map_csv(
    batch_id: BatchIdPath,
    payload: ImportMappingRequest,
    service: ImportServiceDep,
) -> ImportMappingResponse:
    return service.map_csv(batch_id, payload)
