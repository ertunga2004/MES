"""Validated item imports with explicit preview/approval and UTF-8 BOM reports."""

from __future__ import annotations

import csv
import io
from uuid import uuid4

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, Response, StreamingResponse
from fastapi.templating import Jinja2Templates
from openpyxl import Workbook, load_workbook
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from erp_production.config import PROJECT_ROOT
from erp_production.db import get_db
from erp_production.models import ImportBatch, Item, StockBalance, WorkOrder
from erp_production.schemas import ItemCreate
from erp_production.security import csrf_token, require_ui_authenticated, validate_csrf

router = APIRouter(dependencies=[Depends(require_ui_authenticated)])
templates = Jinja2Templates(directory=str(PROJECT_ROOT / "erp_production" / "templates"))
ITEM_HEADERS = ("code", "name", "uom", "item_type")
MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_IMPORT_ROWS = 500


def _render(request: Request, error: str | None = None, batch: ImportBatch | None = None) -> HTMLResponse:
    return templates.TemplateResponse(request=request, name="imports.html", context={
        "csrf_token": csrf_token(request), "error": error, "batch": batch,
    })


def _read_table(filename: str, contents: bytes) -> list[dict[str, object]]:
    if len(contents) > MAX_UPLOAD_BYTES:
        raise ValueError("Dosya 5 MB sınırını aşamaz.")
    suffix = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
    if suffix == "csv":
        text = contents.decode("utf-8-sig")
        reader = csv.DictReader(io.StringIO(text))
        headers = {str(column).strip().lower() for column in (reader.fieldnames or [])}
        if not set(ITEM_HEADERS).issubset(headers):
            raise ValueError("CSV başlıkları code,name,uom,item_type olmalıdır.")
        return [{str(key).strip().lower(): value for key, value in row.items() if key}
                for row in reader]
    if suffix != "xlsx":
        raise ValueError("Yalnız .xlsx veya UTF-8 CSV dosyası kabul edilir.")
    workbook = load_workbook(io.BytesIO(contents), read_only=True, data_only=True)
    sheet = workbook.active
    values = sheet.iter_rows(values_only=True)
    headers = [str(value).strip().lower() if value is not None else "" for value in next(values, ())]
    if not set(ITEM_HEADERS).issubset(headers):
        raise ValueError("Excel başlıkları code,name,uom,item_type olmalıdır.")
    return [dict(zip(headers, row)) for row in values if any(value is not None for value in row)]


@router.get("/imports", response_class=HTMLResponse)
def imports_page(request: Request) -> HTMLResponse:
    return _render(request)


@router.get("/imports/items/template.xlsx")
def item_template() -> StreamingResponse:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Items"
    sheet.append(ITEM_HEADERS)
    sheet.append(("RAW-001", "Örnek hammadde", "kg", "raw"))
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = "A1:D2"
    for column, width in (("A", 22), ("B", 32), ("C", 12), ("D", 18)):
        sheet.column_dimensions[column].width = width
    output = io.BytesIO()
    workbook.save(output)
    output.seek(0)
    return StreamingResponse(output, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                            headers={"Content-Disposition": 'attachment; filename="items-template.xlsx"'})


@router.post("/imports/items/preview", response_class=HTMLResponse)
async def preview_item_import(request: Request, file: UploadFile = File(...),
                              submitted_csrf: str = Form(..., alias="csrf_token"),
                              db: Session = Depends(get_db)) -> HTMLResponse:
    validate_csrf(request, submitted_csrf)
    contents = await file.read(MAX_UPLOAD_BYTES + 1)
    try:
        table = _read_table(file.filename or "", contents)
    except (ValueError, UnicodeDecodeError, OSError) as exc:
        return _render(request, str(exc))
    if len(table) > MAX_IMPORT_ROWS:
        return _render(request, f"Dosyada en fazla {MAX_IMPORT_ROWS} satır olabilir.")
    valid: list[dict[str, str]] = []
    errors: list[dict[str, str]] = []
    seen: set[str] = set()
    existing = set(db.scalars(select(Item.code)).all())
    for row_number, raw in enumerate(table, start=2):
        try:
            data = ItemCreate.model_validate({key: raw.get(key) for key in ITEM_HEADERS})
            if data.code in existing:
                raise ValueError(f"Ürün kodu {data.code} veritabanında zaten var.")
            if data.code in seen:
                raise ValueError(f"Ürün kodu {data.code} dosyada tekrarlanıyor.")
            seen.add(data.code)
            valid.append(data.model_dump(mode="json"))
        except (ValidationError, ValueError, TypeError) as exc:
            detail = "; ".join(error["msg"] for error in exc.errors()) if isinstance(exc, ValidationError) else str(exc)
            errors.append({"row": str(row_number), "message": detail})
    batch = ImportBatch(token=str(uuid4()), entity="items", rows=valid, errors=errors,
                        status="PREVIEW", actor=request.session.get("username", "local-user"))
    db.add(batch)
    db.commit()
    db.refresh(batch)
    return _render(request, batch=batch)


@router.post("/imports/items/{token}/commit", response_class=HTMLResponse)
def commit_item_import(token: str, request: Request,
                       confirm_valid: bool = Form(False),
                       submitted_csrf: str = Form(..., alias="csrf_token"),
                       db: Session = Depends(get_db)) -> HTMLResponse:
    validate_csrf(request, submitted_csrf)
    batch = db.scalar(select(ImportBatch).where(ImportBatch.token == token, ImportBatch.entity == "items"))
    if batch is None:
        raise HTTPException(status_code=404, detail="İçe aktarma önizlemesi bulunamadı.")
    if batch.status != "PREVIEW":
        return _render(request, f"Bu önizleme artık kullanılamaz ({batch.status}).", batch)
    if not batch.rows:
        return _render(request, "Eklenecek geçerli satır yok.", batch)
    if batch.errors and not confirm_valid:
        return _render(request, "Önizlemede hatalı satırlar var. Hatalı satırları atlayıp yalnız geçerli olanları aktarmak için açıkça onaylayın.", batch)
    db.add_all([Item(**row) for row in batch.rows])
    try:
        db.flush()
        db.add_all([StockBalance(item_id=item.id, on_hand=0) for item in db.scalars(
            select(Item).where(Item.code.in_([row["code"] for row in batch.rows]))
        ).all()])
        batch.status = "COMMITTED"
        db.commit()
    except IntegrityError:
        db.rollback()
        return _render(request, "Onay sırasında bir ürün kodu başka bir kullanıcı tarafından eklenmiş. Dosyayı düzeltip yeniden önizleyin.", batch)
    return _render(request, f"{len(batch.rows)} ürün içe aktarıldı.", batch)


def _csv_response(filename: str, headers: tuple[str, ...], rows: list[tuple[object, ...]]) -> Response:
    text = io.StringIO(newline="")
    writer = csv.writer(text)
    writer.writerow(headers)
    writer.writerows(rows)
    content = b"\xef\xbb\xbf" + text.getvalue().encode("utf-8")
    return Response(content, media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@router.get("/exports/stock.csv")
def export_stock(db: Session = Depends(get_db)) -> Response:
    items = db.scalars(select(Item).options(joinedload(Item.stock_balance)).order_by(Item.code)).all()
    rows = [(item.code, item.name, item.uom, item.item_type, str(item.stock_balance.on_hand if item.stock_balance else 0)) for item in items]
    return _csv_response("stock-report.csv", ("code", "name", "uom", "item_type", "on_hand"), rows)


@router.get("/exports/work-orders.csv")
def export_work_orders(db: Session = Depends(get_db)) -> Response:
    orders = db.scalars(select(WorkOrder).options(joinedload(WorkOrder.product), joinedload(WorkOrder.station))
                        .order_by(WorkOrder.created_at, WorkOrder.id)).all()
    rows = [(order.wo_no, order.mes_job_id, order.product.code, order.station.code, order.target_qty,
             order.completed_qty, order.status, order.mes_sync_status,
             order.planned_start.isoformat() if order.planned_start else "",
             order.planned_end.isoformat() if order.planned_end else "") for order in orders]
    return _csv_response("work-orders-report.csv", ("wo_no", "mes_job_id", "product_code", "station_code",
                        "target_qty", "completed_qty", "status", "mes_sync_status", "planned_start_utc", "planned_end_utc"), rows)
