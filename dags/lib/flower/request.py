from enum import Enum
from typing import TypeVar, Generic, Type, List

import requests
from pydantic import BaseModel
from requests import Response

from lib.flower import ApiAuth
from lib.flower.errors import AuthorizationError, AuthenticationError

T = TypeVar("T", bound=BaseModel)


class HttpMethod(Enum):
    GET = "GET"
    POST = "POST"
    PATCH = "PATCH"
    PUT = "PUT"
    DELETE = "DELETE"


class ApiRequest(Generic[T]):
    base_url: str
    auth: ApiAuth
    method: HttpMethod
    path: str
    param: dict
    body: dict
    headers: dict
    model: Type[T] | None

    def __init__(
        self,
        base_url: str,
        auth: ApiAuth,
        method: HttpMethod,
        path: str,
        param: dict = None,
        body: dict = None,
        headers: dict = None,
        model: Type[T] = None,
    ):
        self.base_url = base_url
        self.auth = auth
        self.method = method
        self.path = path
        self.param = param
        self.body = body
        self.headers = headers
        self.model = model

    def execute(self, retried: bool = False) -> Response:
        try:
            return self._execute()
        except AuthenticationError as ae:
            if retried:
                raise ae
            self.auth.refresh()
            return self.execute(retried=True)
        except AuthorizationError as ae:
            if retried:
                raise ae
            self.auth.login()
            return self.execute(retried=True)

    def _execute(self) -> Response:
        if self.method == HttpMethod.GET:
            request_func = requests.get
        elif self.method == HttpMethod.POST:
            request_func = requests.post
        elif self.method == HttpMethod.PATCH:
            request_func = requests.patch
        elif self.method == HttpMethod.PUT:
            request_func = requests.put
        elif self.method == HttpMethod.DELETE:
            request_func = requests.delete
        else:
            raise ValueError(f"invalid http method: {self.method}")

        path = "/" + self.path if not self.path.startswith("/") else self.path
        url = self.base_url.rstrip("/") + path

        headers = {
            "Authorization": f"Bearer {self.auth.token}",
            "X-Audited-By": "true",
            **(self.headers or {}),
        }

        response = request_func(
            url=url,
            headers=headers,
            json=self.body,
            params=self.param
        )

        if response.status_code == 401:
            raise AuthorizationError(f"invalid token: {self.auth.token}")
        elif response.status_code == 403:
            raise AuthenticationError(f"invalid token: {self.auth.token}")
        elif response.status_code != 200:
            raise ValueError(f"invalid response: {response.text}")

        return response

    def validate_or_none(self) -> T | None:
        response = self.execute()
        response.raise_for_status()
        if self.model is None:
            raise ValueError("model is not defined")
        # 서버가 null을 반환하면 본문이 비어 있거나 "null"입니다.
        content = response.json() if response.content else None
        if content is None:
            return None
        return self.model.model_validate(content)

    def validate(self) -> T:
        model: T | None = self.validate_or_none()
        if model is None:
            raise ValueError("response is empty")
        return model

    def validate_all(self) -> List[T]:
        response = self.execute()
        response.raise_for_status()
        if self.model is None:
            raise ValueError("model is not defined")
        return [self.model.model_validate(item) for item in response.json()]
