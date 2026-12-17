import contextlib
from typing import Union

from celery import shared_task
from django.conf import settings
from slack import WebClient
from slack.errors import SlackApiError

from src.accounts.models import Account, User
from src.authentication.enums import (
    OktaLogoutFormat,
    OktaIssSubData,
    OktaEmailSubData,
)
from src.authentication.services.exceptions import (
    AuthException,
)
from src.authentication.services.google import (
    GoogleAuthService,
)
from src.authentication.services.microsoft import (
    MicrosoftAuthService,
)
from src.authentication.services.okta_logout import (
    OktaLogoutService,
)
from src.logs.events import AuditEventService


@shared_task(ignore_result=True)
def send_new_signup_notification(account_id: int):

    channel = settings.SLACK_CONFIG['SIGNUP_CHANNEL']
    token = settings.SLACK_CONFIG['MARVIN_TOKEN']
    if not token:
        return
    account = Account.objects.by_id(account_id).first()
    if not account:
        return

    user = User.objects.on_account(account_id).account_owner().first()
    if not user:
        return

    name, email = f'{user.first_name} {user.last_name}', user.email

    if account.name:
        text = f'*{account.name}* just signed up by *{name}* / {email}'
    else:
        text = f'A new account just signed up by *{name}* / {email}'

    client = WebClient(token=token)
    try:
        client.chat_postMessage(
            channel=channel,
            blocks=[
                {
                    'type': 'section',
                    'text': {
                        'type': 'mrkdwn',
                        'text': text,
                    },
                },
            ],
            text='A new account just signed up',
        )
    except SlackApiError as ex:
        AuditEventService.slack_new_signup_failed(
            account_id=account_id,
            channel=channel,
            error=ex.response.get('error'),
        )


@shared_task(
    autoretry_for=(User.DoesNotExist,),
    retry_kwargs={'max_retries': 3},
    retry_backoff=True,
)
def update_microsoft_contacts(user_id: int):
    user = User.objects.get(id=user_id)
    service = MicrosoftAuthService()
    with contextlib.suppress(AuthException):
        service.update_user_contacts(user)


@shared_task(
    autoretry_for=(User.DoesNotExist,),
    retry_kwargs={'max_retries': 3},
    retry_backoff=True,
)
def update_google_contacts(user_id: int):
    user = User.objects.get(id=user_id)
    service = GoogleAuthService()
    with contextlib.suppress(AuthException):
        service.update_user_contacts(user)


@shared_task(ignore_result=True)
def process_okta_logout(
    logout_token: str,
    logout_format: OktaLogoutFormat.LITERALS,
    data: Union[OktaIssSubData, OktaEmailSubData],
):
    """
    Process Okta Back-Channel Logout request.

    This task:
    1. Validates the logout_token (bearer token)
    2. Processes logout based on token type (iss_sub or email)
    """
    service = OktaLogoutService()
    service.process_logout(
        token=logout_token,
        logout_format=logout_format,
        data=data,
    )
