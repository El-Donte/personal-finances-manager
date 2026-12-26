from typing import Annotated

from fastapi import APIRouter, Depends, File, Path, Query, UploadFile, status

from app.api.dependencies import get_import_service
from app.api.responses import build_error_responses
from app.core.enums import ImportRowStatus
from app.schemas.dto.import_data import (
    ImportBatchRead,
    ImportBatchUploadResponse,
    ImportCommitResponse,
    ImportMappingRequest,
    ImportMappingResponse,
    ImportPreviewFilter,
    ImportPreviewResponse,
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


@router.get(
    "/{batch_id}/preview",
    response_model=ImportPreviewResponse,
    responses=build_error_responses(404),
    summary="Предпросмотр строк импорта с фильтрацией и пагинацией",
)
def preview_batch(
    batch_id: BatchIdPath,
    service: ImportServiceDep,
    row_status: Annotated[
        ImportRowStatus | None,
        Query(description="Фильтр по статусу строки"),
    ] = None,
    limit: Annotated[
        int,
        Query(ge=1, le=200, description="Количество записей на странице"),
    ] = 50,
    offset: Annotated[
        int,
        Query(ge=0, description="Смещение для пагинации"),
    ] = 0,
) -> ImportPreviewResponse:
    filters = ImportPreviewFilter(row_status=row_status, limit=limit, offset=offset)
    return service.preview_batch(batch_id, filters)


@router.post(
    "/{batch_id}/commit",
    response_model=ImportCommitResponse,
    responses=build_error_responses(404),
    summary="Выполнить частичный импорт валидных строк в журнал операций",
)
def commit_batch(
    batch_id: BatchIdPath,
    service: ImportServiceDep,
) -> ImportCommitResponse:
    return service.commit_batch(batch_id)


@router.get(
    "/{batch_id}",
    response_model=ImportBatchRead,
    responses=build_error_responses(404),
    summary="Получить сведения и сводку по пакету импорта",
)
def get_batch(
    batch_id: BatchIdPath,
    service: ImportServiceDep,
) -> ImportBatchRead:
    return service.get_batch(batch_id)
