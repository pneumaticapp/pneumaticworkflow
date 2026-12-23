import pytest
from django.db import transaction

from src.generics.on_commit import call_on_commit
from src.processes.tasks.webhooks import send_task_returned_webhook

pytestmark = pytest.mark.django_db(transaction=True)


class CustomError(Exception):
    pass


def test_call_on_commit__no_transaction__call_now():

    # arrange
    value = 'value'

    # act
    result = call_on_commit(lambda: value)

    # assert
    assert result == value


def test_call_on_commit__no_transaction_error__raise():

    # arrange
    def fail():
        raise CustomError

    # act / assert
    with pytest.raises(CustomError):
        call_on_commit(fail)


def test_call_on_commit__commit__call_in_order():

    # arrange
    calls = []

    # act
    with transaction.atomic():
        result = call_on_commit(lambda: calls.append(1))
        call_on_commit(lambda: calls.append(2))
        with transaction.atomic():
            call_on_commit(lambda: calls.append(3))
        call_on_commit(lambda: calls.append(4))
        calls_before_commit = list(calls)

    # assert
    assert result is None
    assert calls_before_commit == []
    assert calls == [1, 2, 3, 4]


def test_call_on_commit__rollback__not_called():

    # arrange
    calls = []

    # act
    with pytest.raises(CustomError), transaction.atomic():
        call_on_commit(lambda: calls.append(1))
        raise CustomError

    # assert
    assert calls == []


def test_call_on_commit__nested_rollback__drop_only_nested_calls():

    # arrange
    calls = []

    # act
    with transaction.atomic():
        call_on_commit(lambda: calls.append(1))
        with pytest.raises(CustomError), transaction.atomic():
            call_on_commit(lambda: calls.append(2))
            raise CustomError
        call_on_commit(lambda: calls.append(3))

    # assert
    assert calls == [1, 3]


def test_call_on_commit__call_failed__run_the_rest():

    # arrange
    calls = []

    def fail():
        raise CustomError

    # act
    with transaction.atomic():
        call_on_commit(lambda: calls.append(1))
        call_on_commit(fail)
        call_on_commit(lambda: calls.append(2))

    # assert
    assert calls == [1, 2]


def test_on_commit_task__delay_in_transaction__sent_after_commit(mocker):

    # arrange
    apply_async_mock = mocker.patch(
        'src.generics.on_commit.CeleryTask.apply_async',
    )
    task_kwargs = {'user_id': 1, 'account_id': 2, 'payload': {'id': 3}}

    # act
    with transaction.atomic():
        result = send_task_returned_webhook.delay(**task_kwargs)
        calls_count_before_commit = apply_async_mock.call_count

    # assert
    assert result is None
    assert calls_count_before_commit == 0
    apply_async_mock.assert_called_once_with((), task_kwargs)


def test_on_commit_task__delay_rollback__not_sent(mocker):

    # arrange
    apply_async_mock = mocker.patch(
        'src.generics.on_commit.CeleryTask.apply_async',
    )

    # act
    with pytest.raises(CustomError), transaction.atomic():
        send_task_returned_webhook.delay(user_id=1, account_id=2, payload={})
        raise CustomError

    # assert
    apply_async_mock.assert_not_called()


def test_on_commit_task__delay_no_transaction__return_result(mocker):

    # arrange
    async_result_mock = mocker.Mock()
    apply_async_mock = mocker.patch(
        'src.generics.on_commit.CeleryTask.apply_async',
        return_value=async_result_mock,
    )
    task_kwargs = {'user_id': 1, 'account_id': 2, 'payload': {}}

    # act
    result = send_task_returned_webhook.delay(**task_kwargs)

    # assert
    assert result is async_result_mock
    apply_async_mock.assert_called_once_with((), task_kwargs)
