import pytest
from slack.errors import SlackApiError

from src.authentication.tasks import send_new_signup_notification
from src.processes.tests.fixtures import (
    create_test_account,
    create_test_owner,
)

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize('token', [None, ''])
def test_send_new_signup_notification__no_token__skip(
    mocker,
    settings,
    django_assert_num_queries,
    token,
):

    # arrange
    settings.SLACK_CONFIG = {
        'SIGNUP_CHANNEL': '#signups',
        'MARVIN_TOKEN': token,
    }
    account = create_test_account()
    create_test_owner(account=account)
    web_client_mock = mocker.patch('src.authentication.tasks.WebClient')
    slack_new_signup_failed_mock = mocker.patch(
        'src.authentication.tasks.AuditEventService.'
        'slack_new_signup_failed',
    )

    # act
    with django_assert_num_queries(0):
        send_new_signup_notification(account_id=account.id)

    # assert
    web_client_mock.assert_not_called()
    slack_new_signup_failed_mock.assert_not_called()


def test_send_new_signup_notification__account_not_found__skip(
    mocker,
    settings,
):

    # arrange
    settings.SLACK_CONFIG = {
        'SIGNUP_CHANNEL': '#signups',
        'MARVIN_TOKEN': 'xoxb-token',
    }
    account = create_test_account()
    create_test_owner(account=account)
    account_id = account.id
    account.delete()
    web_client_mock = mocker.patch('src.authentication.tasks.WebClient')
    slack_new_signup_failed_mock = mocker.patch(
        'src.authentication.tasks.AuditEventService.'
        'slack_new_signup_failed',
    )

    # act
    send_new_signup_notification(account_id=account_id)

    # assert
    web_client_mock.assert_not_called()
    slack_new_signup_failed_mock.assert_not_called()


def test_send_new_signup_notification__owner_not_found__skip(
    mocker,
    settings,
):

    # arrange
    settings.SLACK_CONFIG = {
        'SIGNUP_CHANNEL': '#signups',
        'MARVIN_TOKEN': 'xoxb-token',
    }
    account = create_test_account()
    web_client_mock = mocker.patch('src.authentication.tasks.WebClient')
    slack_new_signup_failed_mock = mocker.patch(
        'src.authentication.tasks.AuditEventService.'
        'slack_new_signup_failed',
    )

    # act
    send_new_signup_notification(account_id=account.id)

    # assert
    web_client_mock.assert_not_called()
    slack_new_signup_failed_mock.assert_not_called()


def test_send_new_signup_notification__account_with_name__ok(
    mocker,
    settings,
):

    # arrange
    settings.SLACK_CONFIG = {
        'SIGNUP_CHANNEL': '#signups',
        'MARVIN_TOKEN': 'xoxb-token',
    }
    account = create_test_account(name='Test Company')
    create_test_owner(account=account)
    web_client_mock = mocker.patch('src.authentication.tasks.WebClient')
    chat_post_message_mock = web_client_mock.return_value.chat_postMessage
    slack_new_signup_failed_mock = mocker.patch(
        'src.authentication.tasks.AuditEventService.'
        'slack_new_signup_failed',
    )

    # act
    send_new_signup_notification(account_id=account.id)

    # assert
    web_client_mock.assert_called_once_with(token='xoxb-token')
    chat_post_message_mock.assert_called_once_with(
        channel='#signups',
        blocks=[
            {
                'type': 'section',
                'text': {
                    'type': 'mrkdwn',
                    'text': (
                        '*Test Company* just signed up by *John Doe* / '
                        'owner@pneumatic.app'
                    ),
                },
            },
        ],
        text='A new account just signed up',
    )
    slack_new_signup_failed_mock.assert_not_called()


def test_send_new_signup_notification__account_without_name__ok(
    mocker,
    settings,
):

    # arrange
    settings.SLACK_CONFIG = {
        'SIGNUP_CHANNEL': '#signups',
        'MARVIN_TOKEN': 'xoxb-token',
    }
    account = create_test_account(name='')
    create_test_owner(account=account)
    web_client_mock = mocker.patch('src.authentication.tasks.WebClient')
    chat_post_message_mock = web_client_mock.return_value.chat_postMessage
    slack_new_signup_failed_mock = mocker.patch(
        'src.authentication.tasks.AuditEventService.'
        'slack_new_signup_failed',
    )

    # act
    send_new_signup_notification(account_id=account.id)

    # assert
    web_client_mock.assert_called_once_with(token='xoxb-token')
    chat_post_message_mock.assert_called_once_with(
        channel='#signups',
        blocks=[
            {
                'type': 'section',
                'text': {
                    'type': 'mrkdwn',
                    'text': (
                        'A new account just signed up by *John Doe* / '
                        'owner@pneumatic.app'
                    ),
                },
            },
        ],
        text='A new account just signed up',
    )
    slack_new_signup_failed_mock.assert_not_called()


def test_send_new_signup_notification__slack_api_error__event_created(
    mocker,
    settings,
):

    # arrange
    settings.SLACK_CONFIG = {
        'SIGNUP_CHANNEL': '#signups',
        'MARVIN_TOKEN': 'xoxb-token',
    }
    account = create_test_account(name='Test Company')
    create_test_owner(account=account)
    web_client_mock = mocker.patch('src.authentication.tasks.WebClient')
    chat_post_message_mock = web_client_mock.return_value.chat_postMessage
    chat_post_message_mock.side_effect = SlackApiError(
        message='The request to the Slack API failed.',
        response={'ok': False, 'error': 'account_inactive'},
    )
    slack_new_signup_failed_mock = mocker.patch(
        'src.authentication.tasks.AuditEventService.'
        'slack_new_signup_failed',
    )

    # act
    send_new_signup_notification(account_id=account.id)

    # assert
    web_client_mock.assert_called_once_with(token='xoxb-token')
    chat_post_message_mock.assert_called_once_with(
        channel='#signups',
        blocks=[
            {
                'type': 'section',
                'text': {
                    'type': 'mrkdwn',
                    'text': (
                        '*Test Company* just signed up by *John Doe* / '
                        'owner@pneumatic.app'
                    ),
                },
            },
        ],
        text='A new account just signed up',
    )
    slack_new_signup_failed_mock.assert_called_once_with(
        account_id=account.id,
        channel='#signups',
        error='account_inactive',
    )
