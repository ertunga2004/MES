# Ürün Rotası Operasyon Çıktısı Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ürün rotası sayfasında son operasyon dâhil her normal adımın çıktı kalemi seçilebilsin.

**Architecture:** Son adımın çıktı seçimini kilitleyen tarayıcı kuralını kaldır; rota doğrulamasında son çıktının rota mamulüne eşit olma zorunluluğunu kaldır. Aktif çıktı türü, girdi zinciri ve PASS_THROUGH kuralları korunur.

**Tech Stack:** FastAPI, SQLAlchemy, Jinja2, pytest, Ruff.

**Spec:** `docs/superpowers/specs/2026-11-30-route-operation-output-selection-design.md`

## Global Constraints

- Rota hedefi aktif `finished` kalem olmaya devam eder.
- Çıktı aktif `semi` veya `finished` kalem olmalıdır.
- Sonraki operasyonun girdisi önceki operasyonun çıktısıyla eşleşir.
- `PASS_THROUGH` adımında girdi ve çıktı kalemi/miktarı aynı kalır.
- Kapsam yalnız rota sayfası ve rota doğrulamasıdır; BOM, iş emri ve MES uygulama kodu değişmez.
- ERP klasöründe Git metadata yoktur; commit adımı uygulanmaz.

## Review Focus

- **Son adımda semi çıktı:** Aktif semi seçimi kaydedilebilmeli. Test: `tests/test_bom_tree.py::test_route_accepts_active_semi_as_last_output`.
- **Geçersiz çıktı:** Raw veya pasif çıktı kabul edilmemeli. Test: mevcut rota doğrulama testi ve yeni pasif çıktı kontrolü.
- **PASS_THROUGH:** Çıktı alanı girdiden ayrı seçilememeli. Test: güncellenen `tests/test_bom_tree.py::test_route_editor_keeps_step_order_and_passthrough_controls` ve tarayıcı kontrolü.
- **Rota ürünü değişimi:** Varsayılan çıktı yeni mamule geçmeli; özel seçim korunmalı. Test: tarayıcıda `/routes` formu.

---

### Task 1: Son operasyon çıktısını seçilebilir yap

**Files:**
- Modify: `erp_production/templates/routes.html`
- Modify: `erp_production/routing.py`
- Modify: `tests/test_bom_tree.py`

**Interfaces:**
- `RouteTemplateCreate` ve `RouteStepInput` şemaları değişmez.
- `validate_route(db, product_item_id, steps)` son çıktının rota mamulüyle aynı olmasını aramaz; aktif çıktı türü, sıralama, zincir ve PASS_THROUGH doğrulamaları sürer.
- Formda son normal adımın `data-output` alanı seçilebilir; yalnız PASS_THROUGH çıktısı kilitlidir.

- [x] `test_route_accepts_active_semi_as_last_output` testini yaz; tek adımlı finished rota aktif semi çıktı ile oluşturulabilsin.
- [x] Son çıktı için pasif semi kalemin reddedildiğini doğrulayan testi ekle.
- [x] `test_route_editor_keeps_step_order_and_passthrough_controls` testini güncelle; normal son adım kilitlenmemeli, PASS_THROUGH kilitli kalmalı.
- [x] Rota hedefli testleri çalıştırıp son-adım ürün eşitliği ve çıktı kilidi yüzünden beklenen başarısızlığı doğrula.
- [x] `routing.py::validate_route` içinden yalnız son çıktı/rota mamulü eşitliği zorunluluğunu kaldır; diğer kontrolleri koru.
- [x] `routes.html` içindeki çıktı kilidini yalnız PASS_THROUGH için uygula; seçili rota mamulü varsayılanını, ürün değiştirme ve yeni adım davranışlarını tasarıma göre düzenle.
- [x] Rota hedefli testleri, ardından `.venv/bin/pytest` ve `.venv/bin/ruff check .` çalıştır.
- [x] `/routes` sayfasında normal operasyon için çıktı listesinin etkin ve yarı mamul seçeneklerini içerdiğini, PASS_THROUGH çıktısının kilitli kaldığını elle doğrula. Ürün değişimi ve yeni adım varsayılanı ilgili JS mantığında korunuyor.
