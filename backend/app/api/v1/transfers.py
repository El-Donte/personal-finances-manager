from typing import Annotated

from fastapi import APIRouter, Depends, Path, status

from app.api.dependencies import get_transfer_service
from app.api.responses import build_error_responses
from app.schemas.dto.transfer import TransferCreate, TransferRead, TransferUpdate
from app.services.transfer_service import TransferService

router = APIRouter(prefix="/transfers", tags=["transfers"])

TransferServiceDep = Annotated[TransferService, Depends(get_transfer_service)]
TransferIdPath = Annotated[int, Path(gt=0, description="Идентификатор перевода")]


@router.get(
    "",
    response_model=list[TransferRead],
    summary="Список переводов между счетами",
)
def list_transfers(service: TransferServiceDep) -> list[TransferRead]:
    return service.list_transfers()


@router.post(
    "",
    response_model=TransferRead,
    status_code=status.HTTP_201_CREATED,
    responses=build_error_responses(404, 409),
    summary="Создать перевод между счетами",
)
def create_transfer(
    payload: TransferCreate,
    service: TransferServiceDep,
) -> TransferRead:
    return service.create_transfer(payload)


@router.get(
    "/{transfer_id}",
    response_model=TransferRead,
    responses=build_error_responses(404),
    summary="Получить перевод по ID",
)
def get_transfer(
    transfer_id: TransferIdPath,
    service: TransferServiceDep,
) -> TransferRead:
    return service.get_transfer(transfer_id)


@router.patch(
    "/{transfer_id}",
    response_model=TransferRead,
    responses=build_error_responses(404, 409),
    summary="Изменить перевод между счетами",
)
def update_transfer(
    transfer_id: TransferIdPath,
    payload: TransferUpdate,
    service: TransferServiceDep,
) -> TransferRead:
    return service.update_transfer(transfer_id, payload)


@router.delete(
    "/{transfer_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=build_error_responses(404, 409),
    summary="Удалить перевод и связанные операции",
)
def delete_transfer(
    transfer_id: TransferIdPath,
    service: TransferServiceDep,
) -> None:
    service.delete_transfer(transfer_id)
