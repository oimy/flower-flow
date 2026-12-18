from typing import Type

from lib.flower import ApiClient
from lib.flower.request import HttpMethod, ApiRequest, T


class FlowerApi:
    client: ApiClient

    def __init__(self, client: ApiClient):
        self.client = client

    def _get(self, path: str, param: dict = None, headers: dict = None, model: Type[T] = None) -> ApiRequest[T]:
        return ApiRequest(
            base_url=self.client.base_url,
            auth=self.client.auth,
            method=HttpMethod.GET,
            path=path,
            param=param,
            headers=headers,
            model=model
        )

    def _post(self, path: str, param: dict = None, headers: dict = None, body: dict = None, model: Type[T] = None) -> \
        ApiRequest[T]:
        return ApiRequest(
            base_url=self.client.base_url,
            auth=self.client.auth,
            method=HttpMethod.POST,
            path=path,
            param=param,
            body=body,
            headers=headers,
            model=model
        )

    def _patch(self, path: str, param: dict = None, headers: dict = None, body: dict = None, model: Type[T] = None) -> \
        ApiRequest[T]:
        return ApiRequest(
            base_url=self.client.base_url,
            auth=self.client.auth,
            method=HttpMethod.PATCH,
            path=path,
            param=param,
            body=body,
            headers=headers,
            model=model
        )

    def _delete(self, path: str, param: dict = None, headers: dict = None, model: Type[T] = None) -> ApiRequest[T]:
        return ApiRequest(
            base_url=self.client.base_url,
            auth=self.client.auth,
            method=HttpMethod.DELETE,
            path=path,
            param=param,
            headers=headers,
            model=model
        )
