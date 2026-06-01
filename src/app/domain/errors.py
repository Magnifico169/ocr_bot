class AppError(Exception):
    pass


class UnsupportedFormatError(AppError):
    def __init__(self, extension: str) -> None:
        super().__init__(f"Неподдерживаемый формат: {extension}")
        self.extension = extension


class PageLimitExceededError(AppError):
    def __init__(self, max_pages: int) -> None:
        super().__init__(f"Документ превышает ограничение в {max_pages} страниц")
        self.max_pages = max_pages


class DocumentNotFoundError(AppError):
    pass


class ProcessingFailedError(AppError):
    pass


class StorageError(AppError):
    pass
