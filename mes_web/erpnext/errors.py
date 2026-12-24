"""ERPNext istemcisinin hataları."""


class ErpUnavailable(RuntimeError):
    """ERPNext'e ulaşılamadı veya sunucu isteği karşılayamadı."""


class ErpResponseError(RuntimeError):
    """ERPNext isteği reddetti veya beklenmeyen biçimde yanıtladı."""

    def __init__(self, message: str, *, status_code: int | None = None, sebep: str = "") -> None:
        super().__init__(message)
        self.status_code = status_code
        self.sebep = sebep  # ERPNext'in kısa hata iletisi (yalnız yazımda)
