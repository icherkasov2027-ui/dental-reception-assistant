from abc import ABC, abstractmethod
from app.models import ProviderRequest, ProviderResponse


class ProviderError(Exception):
    def __init__(
        self,
        kind: str,
        message: str,
        retryable: bool = False,
        status_code: int = 502,
    ) -> None:
        super().__init__(message)
        self.kind = kind
        self.message = message
        self.retryable = retryable
        self.status_code = status_code


class BaseProvider(ABC):
    name: str = "base"

    @abstractmethod
    def generate(self, request: ProviderRequest) -> ProviderResponse:
        raise NotImplementedError