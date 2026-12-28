"""Ошибки API: код для программы и понятный текст для человека."""


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def forbidden(message: str = "У вас нет прав на это действие") -> ApiError:
    return ApiError(403, "forbidden", message)


def not_found(message: str = "Не найдено") -> ApiError:
    return ApiError(404, "not_found", message)


def conflict(code: str, message: str) -> ApiError:
    return ApiError(409, code, message)
