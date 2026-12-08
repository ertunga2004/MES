"""Request and response schemas for product, BOM, and stock APIs."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from erp_production.quantities import parse_quantity

ItemType = Literal["raw", "semi", "finished"]
PackageSize = Literal["P1", "P2", "P3"]
MoveType = Literal["RECEIPT", "ISSUE", "ADJUSTMENT", "SCRAP"]


class ItemCreate(BaseModel):
    code: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=160)
    uom: str = Field(min_length=1, max_length=16)
    item_type: ItemType
    package_size: PackageSize | None = None
    package_box_item_id: int | None = Field(default=None, gt=0)
    minimum_stock: int | None = Field(default=None, ge=0)

    @field_validator("code", "name", "uom")
    @classmethod
    def trim_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Bu alan boş bırakılamaz.")
        return value

    @field_validator("package_size", mode="before")
    @classmethod
    def normalize_package_size(cls, value: object) -> object:
        return value.strip().upper() if isinstance(value, str) else value


class ItemUpdate(BaseModel):
    code: str | None = Field(default=None, min_length=1, max_length=64)
    name: str | None = Field(default=None, min_length=1, max_length=160)
    uom: str | None = Field(default=None, min_length=1, max_length=16)
    item_type: ItemType | None = None
    active: bool | None = None
    package_size: PackageSize | None = None
    package_box_item_id: int | None = Field(default=None, gt=0)
    minimum_stock: int | None = Field(default=None, ge=0)

    @field_validator("package_size", mode="before")
    @classmethod
    def normalize_package_size(cls, value: object) -> object:
        return value.strip().upper() if isinstance(value, str) else value


class ItemRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    uom: str
    item_type: ItemType
    active: bool
    package_size: PackageSize | None = None
    package_box_item_id: int | None = None
    box_equivalent: int | None = None
    minimum_stock: int | None = None


class BomLineInput(BaseModel):
    component_item_id: int = Field(gt=0)
    qty_per_unit: Decimal = Field(gt=0, max_digits=14, decimal_places=4)
    operation_seq: int | None = Field(default=None, gt=0)
    parent_line_id: int | None = Field(default=None, gt=0)

    @field_validator("qty_per_unit", mode="before")
    @classmethod
    def normalize_quantity(cls, value: object) -> Decimal:
        return parse_quantity(value)


class BomCreate(BaseModel):
    product_item_id: int = Field(gt=0)
    version: int = Field(ge=1)
    active: bool = False
    lines: list[BomLineInput] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_components(self) -> "BomCreate":
        keys = [(line.parent_line_id, line.component_item_id) for line in self.lines]
        if len(keys) != len(set(keys)):
            raise ValueError("Bu bileşen aynı BOM satırının altında zaten var. Mevcut satırı düzenleyin.")
        return self


class BomUpdate(BaseModel):
    version: int | None = Field(default=None, ge=1)
    active: bool | None = None
    lines: list[BomLineInput] | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def unique_components(self) -> "BomUpdate":
        if self.lines is not None:
            keys = [(line.parent_line_id, line.component_item_id) for line in self.lines]
            if len(keys) != len(set(keys)):
                raise ValueError("Bu bileşen aynı BOM satırının altında zaten var. Mevcut satırı düzenleyin.")
        return self


class BomLineRead(BaseModel):
    id: int
    component_item_id: int
    component_code: str
    component_name: str
    qty_per_unit: Decimal
    operation_seq: int | None = None
    parent_line_id: int | None = None


class BomRead(BaseModel):
    id: int
    product_item_id: int
    product_code: str
    product_name: str
    version: int
    active: bool
    lines: list[BomLineRead]


class StockMovementCreate(BaseModel):
    item_id: int = Field(gt=0)
    move_type: MoveType
    quantity: Decimal = Field(max_digits=14, decimal_places=4)
    reason: str | None = Field(default=None, max_length=500)

    @field_validator("quantity", mode="before")
    @classmethod
    def normalize_quantity(cls, value: object) -> Decimal:
        return parse_quantity(value)

    @field_validator("quantity")
    @classmethod
    def nonzero_quantity(cls, value: Decimal) -> Decimal:
        if value == 0:
            raise ValueError("Miktar sıfır olamaz.")
        return value

    @field_validator("reason")
    @classmethod
    def trim_reason(cls, value: str | None) -> str | None:
        return value.strip() if value else None

    @model_validator(mode="after")
    def validate_movement(self) -> "StockMovementCreate":
        if self.move_type in ("RECEIPT", "ISSUE", "SCRAP") and self.quantity <= 0:
            raise ValueError("Giriş ve çıkış miktarı pozitif girilmelidir.")
        if self.move_type in {"ADJUSTMENT", "SCRAP"} and not self.reason:
            raise ValueError("Stok düzeltmesi ve ıskarta için gerekçe zorunludur.")
        return self


class StockMovementRead(BaseModel):
    id: int
    item_id: int
    item_code: str
    item_name: str
    qty: Decimal
    move_type: MoveType
    reason: str | None
    created_at: str


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=ZoneInfo("Europe/Istanbul"))
    return value.astimezone(timezone.utc)


class WorkOrderCreate(BaseModel):
    product_item_id: int = Field(gt=0)
    bom_id: int = Field(gt=0)
    operation_id: int | None = Field(default=None, gt=0)
    route_template_id: int | None = Field(default=None, gt=0)
    target_qty: int = Field(gt=0)
    planned_start: datetime | None = None
    planned_end: datetime | None = None
    priority: int = Field(default=0, ge=-100, le=100)

    @field_validator("planned_start", "planned_end")
    @classmethod
    def timestamps_to_utc(cls, value: datetime | None) -> datetime | None:
        return _as_utc(value)

    @model_validator(mode="after")
    def validate_schedule(self) -> "WorkOrderCreate":
        if (self.operation_id is None) == (self.route_template_id is None):
            raise ValueError("Tek operasyon veya ürün rotası seçilmelidir.")
        if (self.planned_start is None) != (self.planned_end is None):
            raise ValueError("Plan başlangıç ve bitiş zamanları birlikte girilmelidir.")
        if self.planned_start and self.planned_end and self.planned_end < self.planned_start:
            raise ValueError("Plan bitişi başlangıçtan önce olamaz.")
        return self


class WorkOrderUpdate(WorkOrderCreate):
    expected_version: int = Field(gt=0)


class WorkOrderPlanRequest(BaseModel):
    expected_version: int = Field(gt=0)
    reason: str = Field(default="Planlandı", min_length=1, max_length=500)

    @field_validator("reason")
    @classmethod
    def trim_plan_reason(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Planlama gerekçesi boş olamaz.")
        return value


class WorkOrderCancelRequest(BaseModel):
    expected_version: int = Field(gt=0)
    reason: str = Field(min_length=1, max_length=500)

    @field_validator("reason")
    @classmethod
    def trim_cancel_reason(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("İptal gerekçesi zorunludur.")
        return value


class MaterialCheckRead(BaseModel):
    item_id: int
    item_code: str
    item_name: str
    uom: str
    required_qty: Decimal
    available_qty: Decimal
    shortage_qty: Decimal
    depth: int | None = None
    operation_seq: int | None = None
    parent_item_id: int | None = None
    produced: bool | None = None


class WorkOrderRead(BaseModel):
    id: int
    wo_no: str
    mes_job_id: str
    product_item_id: int
    product_code: str
    product_name: str
    bom_id: int
    bom_version: int
    station_id: int | None
    station_code: str | None
    target_qty: int
    completed_qty: int
    status: str
    mes_sync_status: str
    planned_start: datetime | None
    planned_end: datetime | None
    priority: int
    version: int
    operations: list["WorkOrderOperationRead"] = Field(default_factory=list)


class StationCreate(BaseModel):
    code: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=160)
    mes_station_key: str = Field(min_length=1, max_length=64)

    @field_validator("code", "name", "mes_station_key")
    @classmethod
    def trim_station_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Bu alan boş bırakılamaz.")
        return value

class StationUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    mes_station_key: str | None = Field(default=None, min_length=1, max_length=64)
    active: bool | None = None

    @field_validator("name", "mes_station_key")
    @classmethod
    def trim_update_text(cls, value: str | None) -> str | None:
        value = value.strip() if value else value
        if value == "":
            raise ValueError("Bu alan boş bırakılamaz.")
        return value



class StationOperationCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    package_size: PackageSize | None = None
    box_qty_per_package: int | None = Field(default=None, ge=1)

    @field_validator("name")
    @classmethod
    def trim_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Operasyon adı boş bırakılamaz.")
        return value

    @field_validator("package_size", mode="before")
    @classmethod
    def normalize_package_size(cls, value: object) -> object:
        return value.strip().upper() if isinstance(value, str) else value


class StationOperationUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    active: bool | None = None
    package_size: PackageSize | None = None
    box_qty_per_package: int | None = Field(default=None, ge=1)

    @field_validator("name")
    @classmethod
    def trim_update_name(cls, value: str | None) -> str | None:
        value = value.strip() if value else value
        if value == "":
            raise ValueError("Operasyon adı boş bırakılamaz.")
        return value

    @field_validator("package_size", mode="before")
    @classmethod
    def normalize_package_size(cls, value: object) -> object:
        return value.strip().upper() if isinstance(value, str) else value

    @model_validator(mode="after")
    def has_changes(self) -> "StationOperationUpdate":
        if (self.name is None and self.active is None and self.package_size is None
                and self.box_qty_per_package is None):
            raise ValueError("En az bir operasyon alanı gönderilmelidir.")
        return self


class StationOperationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    station_id: int
    station_code: str
    station_name: str
    name: str
    active: bool
    package_size: PackageSize | None = None
    box_qty_per_package: int | None = None


class StationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    mes_station_key: str
    active: bool
    operations: list[StationOperationRead] = Field(default_factory=list)


class RouteStepInput(BaseModel):
    seq: int = Field(gt=0)
    operation_id: int = Field(gt=0)
    instructions: str | None = Field(default=None, max_length=2000)
    step_type: Literal["TRANSFORM", "PASS_THROUGH"] = "TRANSFORM"
    input_item_id: int | None = Field(default=None, gt=0)
    output_item_id: int = Field(gt=0)
    input_qty: Decimal = Field(default=Decimal("1"), gt=0, max_digits=14, decimal_places=4)
    output_qty: Decimal = Field(default=Decimal("1"), gt=0, max_digits=14, decimal_places=4)
    input_qty_per_output: Decimal | None = Field(default=None, gt=0, max_digits=14, decimal_places=4)

    @field_validator("input_qty", "output_qty", "input_qty_per_output", mode="before")
    @classmethod
    def normalize_quantities(cls, value: object) -> Decimal | None:
        return None if value is None else parse_quantity(value)

    @model_validator(mode="before")
    @classmethod
    def accept_legacy_ratio(cls, values):
        if isinstance(values, dict) and "input_qty" not in values and values.get("input_qty_per_output") is not None:
            values = dict(values)
            values["input_qty"] = values["input_qty_per_output"]
            values.setdefault("output_qty", Decimal("1"))
        return values

    @model_validator(mode="after")
    def synchronize_ratio(self) -> "RouteStepInput":
        self.input_qty_per_output = (self.input_qty / self.output_qty).quantize(Decimal("0.0001"))
        return self

    @field_validator("instructions")
    @classmethod
    def normalize_instructions(cls, value: str | None) -> str | None:
        value = value.strip() if value else None
        return value or None


class RouteTemplateCreate(BaseModel):
    product_item_id: int = Field(gt=0)
    version: int = Field(ge=1)
    active: bool = False
    steps: list[RouteStepInput] = Field(min_length=1)

    @model_validator(mode="after")
    def steps_are_ordered(self) -> "RouteTemplateCreate":
        seqs = [step.seq for step in self.steps]
        if len(seqs) != len(set(seqs)):
            raise ValueError("Rota adım sıra numaraları benzersiz olmalıdır.")
        operation_ids = [step.operation_id for step in self.steps]
        if len(operation_ids) != len(set(operation_ids)):
            raise ValueError("Aynı operasyon rotada birden fazla kez kullanılamaz.")
        if sorted(seqs) != [10 * (index + 1) for index in range(len(seqs))]:
            raise ValueError("Rota adım sıraları 10, 20, 30 biçiminde artmalıdır.")
        return self


class RouteStepRead(BaseModel):
    id: int
    seq: int
    operation_id: int
    station_id: int
    station_code: str
    station_name: str
    operation_name: str
    instructions: str | None
    step_type: Literal["TRANSFORM", "PASS_THROUGH"]
    input_item_id: int | None
    input_item_code: str | None
    input_uom: str | None
    output_item_id: int
    output_item_code: str
    output_uom: str
    input_qty: Decimal
    output_qty: Decimal
    input_qty_per_output: Decimal
    package_size: PackageSize | None = None
    box_qty_per_package: int | None = None


class RouteTemplateRead(BaseModel):
    id: int
    product_item_id: int
    product_code: str
    product_name: str
    version: int
    active: bool
    steps: list[RouteStepRead]


class WorkOrderOperationRead(BaseModel):
    id: int
    seq: int
    mes_job_id: str
    station_id: int
    station_code: str
    station_name: str
    operation_name: str
    instructions: str | None
    step_type: Literal["TRANSFORM", "PASS_THROUGH"]
    input_item_id: int | None
    input_item_code: str | None
    input_uom: str | None
    output_item_id: int
    output_item_code: str
    output_uom: str
    input_qty: Decimal
    output_qty: Decimal
    input_qty_per_output: Decimal
    package_size: PackageSize | None = None
    box_qty_per_package: int | None = None
    target_qty: int
    completed_qty: int
    good_qty: int
    scrap_qty: int
    status: str
    mes_sync_status: str


class OperationScrapCreate(BaseModel):
    qty: int = Field(gt=0)
    reason: str = Field(min_length=1, max_length=500)
    request_id: str = Field(min_length=1, max_length=36)

    @field_validator("reason", "request_id")
    @classmethod
    def trim_scrap_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Bu alan boş bırakılamaz.")
        return value


WorkOrderRead.model_rebuild()


class WorkOrderEventRead(BaseModel):
    id: int
    from_status: str | None
    to_status: str
    reason: str
    actor: str
    created_at: datetime


class ExpectedVersionRequest(BaseModel):
    expected_version: int = Field(gt=0)


class MesOutboxRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    request_id: str
    work_order_id: int
    operation_id: int | None = None
    command: str
    result: str | None
    status: str
    attempts: int
    next_attempt_at: datetime | None
    last_error: str | None
    created_at: datetime
    updated_at: datetime


class MesEvent(BaseModel):
    contract_version: str = Field(min_length=1, max_length=8)
    source_event_id: str = Field(min_length=1, max_length=128)
    mes_job_id: str | None = Field(max_length=39)
    work_order_no: str | None = Field(default=None, max_length=64)
    operation_seq: int | None = Field(default=None, gt=0)
    work_center_code: str | None = Field(default=None, max_length=64)
    unit: str | None = Field(default=None, min_length=1, max_length=16)
    event_type: Literal["PROGRESS", "TARGET_REACHED", "STATION_STATE", "ERROR"]
    occurred_at_utc: datetime
    payload: dict

    @field_validator("source_event_id")
    @classmethod
    def trim_event_id(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("source_event_id boş olamaz.")
        return value

    @field_validator("occurred_at_utc")
    @classmethod
    def event_time_utc(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("occurred_at_utc timezone içermelidir.")
        return value.astimezone(timezone.utc)

    @model_validator(mode="after")
    def validate_event_payload(self) -> "MesEvent":
        if self.contract_version == "2" and self.event_type != "STATION_STATE":
            if not self.work_order_no or self.operation_seq is None or not self.work_center_code:
                raise ValueError("v2 operasyon olayları iş emri numarası, operasyon sırası ve istasyon kodu gerektirir.")
        if self.event_type == "STATION_STATE":
            if self.payload.get("state") not in {"online", "offline"}:
                raise ValueError("STATION_STATE online/offline state gerektirir.")
        else:
            if not self.mes_job_id:
                raise ValueError("Bu olay türü mes_job_id gerektirir.")
            if self.event_type in {"PROGRESS", "TARGET_REACHED"}:
                value = self.payload.get("completed_qty_total")
                if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                    raise ValueError("completed_qty_total negatif olmayan tam sayı olmalıdır.")
            if self.event_type == "ERROR":
                if not isinstance(self.payload.get("code"), str) or not self.payload.get("code"):
                    raise ValueError("ERROR code alanı zorunludur.")
                if not isinstance(self.payload.get("message"), str) or not self.payload.get("message"):
                    raise ValueError("ERROR message alanı zorunludur.")
        return self


class MesEventResult(BaseModel):
    source_event_id: str
    result: str
    original_result: Literal["UNKNOWN_JOB", "WARNING"] | None = Field(default=None)
    mes_job_id: str | None = None
    completed_qty_total: int | None = None
    message: str | None = None


class MesBatchEventResult(BaseModel):
    results: list[MesEventResult]


class MesReconciliationRequest(BaseModel):
    expected_version: int = Field(gt=0)
    reason: str | None = Field(default=None, max_length=350)


class MesReconciliationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    work_order_id: int
    result: str
    erp_completed_qty: int
    mes_completed_qty: int | None
    details: str | None
    created_at: datetime

