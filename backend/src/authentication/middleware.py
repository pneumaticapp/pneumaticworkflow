from urllib.parse import parse_qs

from channels.db import database_sync_to_async
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import ObjectDoesNotExist
from django.utils import translation
from django.utils.deprecation import MiddlewareMixin

from src.authentication.enums import AuthTokenType
from src.authentication.tokens import PneumaticToken
from src.utils.user_agent import get_user_agent


class UserAgentMiddleware(MiddlewareMixin):
    def __call__(self, request):
        request.user_agent = get_user_agent(request)

        return super().__call__(request)


class WebsocketAuthMiddleware:
    def __init__(self, inner):
        self.inner = inner

    async def __call__(self, scope, *args, **kwargs):
        query_string = parse_qs(scope['query_string'])

        if b'auth_token' in query_string:
            token = query_string[b'auth_token'][0]
            try:
                user = await database_sync_to_async(
                    PneumaticToken.get_user_from_token,
                )(token.decode())
            except ObjectDoesNotExist:
                pass
            else:
                scope['user'] = user
                scope['token_type'] = AuthTokenType.USER

        if 'user' not in scope:
            scope['user'] = AnonymousUser()
        return await self.inner(scope, *args, **kwargs)


class UserLocaleMiddleware(MiddlewareMixin):
    """Set Accept-Language at request start; reset locale at request end."""

    def process_request(self, request):
        translation.activate(translation.get_language_from_request(request))

    def process_response(self, request, response):
        translation.deactivate()
        return response
