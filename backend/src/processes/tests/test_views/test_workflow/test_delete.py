from datetime import timedelta
from rest_framework import status

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone

from src.accounts.enums import BillingPlanType
from src.processes.enums import (
    OwnerRole,
    OwnerType,
    TaskStatus,
)
from src.processes.messages.workflow import MSG_PW_0092
from src.processes.models.templates.owner import TemplateOwner
from src.processes.services.exceptions import (
    WorkflowActionServiceException,
)
from src.processes.tests.fixtures import (
    create_test_account,
    create_test_admin,
    create_test_not_admin,
    create_test_owner,
    create_test_template,
    create_test_user,
    create_test_workflow,
)
from src.utils.validation import ErrorCode

pytestmark = pytest.mark.django_db
UserModel = get_user_model()


def test_delete__account_owner__ok(
    mocker,
    api_client,
):
    # arrange
    user = create_test_user(is_account_owner=True)
    workflow = create_test_workflow(user, tasks_count=1)
    api_client.token_authenticate(user)
    terminate_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowActionService.terminate_workflow',
    )

    # act
    response = api_client.delete(f'/workflows/{workflow.id}')

    # assert
    assert response.status_code == 204
    terminate_mock.assert_called_once_with()


def test_delete__template_owner_admin__ok(
    mocker,
    api_client,
):
    # arrange
    user = create_test_user(is_account_owner=False, is_admin=True)
    workflow = create_test_workflow(user, tasks_count=1)
    api_client.token_authenticate(user)
    terminate_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowActionService.terminate_workflow',
    )

    # act
    response = api_client.delete(f'/workflows/{workflow.id}')

    # assert
    assert response.status_code == 204
    terminate_mock.assert_called_once_with()


def test_delete__legacy_workflow_workflow_starter__ok(
    mocker,
    api_client,
):
    # arrange
    account = create_test_account(plan=BillingPlanType.PREMIUM)
    account_owner = create_test_user(
        account=account,
        is_account_owner=True,
    )
    user = create_test_user(
        account=account,
        email='t@t.t',
        is_account_owner=False,
        is_admin=True,
    )

    workflow = create_test_workflow(user, tasks_count=1)
    api_client.token_authenticate(account_owner)
    response_delete = api_client.delete(f'/templates/{workflow.template.id}')
    workflow.refresh_from_db()
    terminate_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowActionService.terminate_workflow',
    )
    api_client.token_authenticate(user)

    # act
    response = api_client.delete(f'/workflows/{workflow.id}')

    # assert
    assert response_delete.status_code == 204
    assert response.status_code == 204
    terminate_mock.assert_called_once_with()
    assert workflow.is_legacy_template is True


def test_delete__template_owner_not_admin__permission_denied(
    mocker,
    api_client,
):
    # arrange
    account_owner = create_test_user()
    user_not_admin = create_test_user(
        account=account_owner.account,
        is_admin=False,
        is_account_owner=False,
        email='t@t.t',
    )
    template = create_test_template(
        user=account_owner,
        is_active=True,
        tasks_count=1,
    )
    TemplateOwner.objects.create(
        role=OwnerRole.OWNER,
        template=template,
        account=account_owner.account,
        type=OwnerType.USER,
        user_id=user_not_admin.id,
    )
    workflow = create_test_workflow(
        template=template,
        user=account_owner,
    )
    terminate_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowActionService.terminate_workflow',
    )
    api_client.token_authenticate(user_not_admin)

    # act
    response = api_client.delete(f'/workflows/{workflow.id}')

    # assert
    assert response.status_code == 403
    assert response.data['detail'] == ''
    terminate_mock.assert_not_called()


def test_delete__service_exception__validation_error(
    mocker,
    api_client,
):
    # arrange
    account_owner = create_test_user()
    user_admin = create_test_user(
        account=account_owner.account,
        is_admin=True,
        is_account_owner=False,
        email='t@t.t',
    )
    message = 'message'
    workflow = create_test_workflow(user_admin, tasks_count=1)
    api_client.token_authenticate(user_admin)
    terminate_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowActionService.terminate_workflow',
        side_effect=WorkflowActionServiceException(message),
    )

    # act
    response = api_client.delete(f'/workflows/{workflow.id}')

    # assert
    assert response.status_code == 400
    assert response.data['code'] == ErrorCode.VALIDATION_ERROR
    assert response.data['message'] == message
    terminate_mock.assert_called_once()


def test_delete__not_authenticated__permission_denied(
    mocker,
    api_client,
):
    # arrange
    user = create_test_user(is_account_owner=True)
    workflow = create_test_workflow(user)
    terminate_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowActionService.terminate_workflow',
    )

    # act
    response = api_client.delete(f'/workflows/{workflow.id}')

    # assert
    assert response.status_code == 401
    message = 'Authentication credentials were not provided.'
    assert response.data['detail'] == message
    terminate_mock.assert_not_called()


def test_delete__not_workflow__not_found(
    mocker,
    api_client,
):
    # arrange
    user = create_test_user(is_account_owner=True)
    workflow = 1
    api_client.token_authenticate(user)
    terminate_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowActionService.terminate_workflow',
    )

    # act
    response = api_client.delete(f'/workflows/{workflow}')

    # assert
    assert response.status_code == 404
    terminate_mock.assert_not_called()


def test_destroy__expired_subscription__permission_denied(api_client, mocker):

    # arrange
    account = create_test_account(
        plan=BillingPlanType.UNLIMITED,
        plan_expiration=timezone.now() - timedelta(hours=1),
    )
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1)
    api_client.token_authenticate(owner)
    terminate_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowActionService.terminate_workflow',
    )

    # act
    response = api_client.delete(f'/workflows/{workflow.id}')

    # assert
    assert response.status_code == 403
    assert response.data['detail'] == ''
    terminate_mock.assert_not_called()


def test_destroy__billing_plan__permission_denied(api_client, mocker):

    # arrange
    account = create_test_account(plan=None)
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1)
    api_client.token_authenticate(owner)
    terminate_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowActionService.terminate_workflow',
    )

    # act
    response = api_client.delete(f'/workflows/{workflow.id}')

    # assert
    assert response.status_code == 403
    assert response.data['detail'] == ''
    terminate_mock.assert_not_called()


def test_destroy__not_owner__permission_denied(api_client, mocker):

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    admin = create_test_admin(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1)
    api_client.token_authenticate(admin)
    terminate_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowActionService.terminate_workflow',
    )

    # act
    response = api_client.delete(f'/workflows/{workflow.id}')

    # assert
    assert response.status_code == 403
    assert response.data['detail'] == ''
    terminate_mock.assert_not_called()


def test_destroy__users_overlimited__permission_denied(api_client, mocker):

    # arrange
    account = create_test_account(
        plan=BillingPlanType.PREMIUM,
        max_users=1,
    )
    owner = create_test_owner(account=account)
    create_test_not_admin(account=account)
    account.active_users = 2
    account.save()
    workflow = create_test_workflow(user=owner, tasks_count=1)
    api_client.token_authenticate(owner)
    terminate_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowActionService.terminate_workflow',
    )

    # act
    response = api_client.delete(f'/workflows/{workflow.id}')

    # assert
    assert response.status_code == 403
    terminate_mock.assert_not_called()


def test_destroy__template_starter_own_workflow__permission_denied(
    api_client,
):
    # arrange
    account = create_test_account()
    template_owner = create_test_user(account=account)
    template = create_test_template(template_owner)

    starter_user = create_test_not_admin(account=account)
    TemplateOwner.objects.create(
        role=OwnerRole.STARTER,
        template=template,
        type=OwnerType.USER,
        user=starter_user,
        account=account,
    )
    workflow = create_test_workflow(template=template, user=starter_user)
    api_client.token_authenticate(starter_user)

    # act
    response = api_client.delete(f'/workflows/{workflow.id}')

    # assert
    assert response.status_code == status.HTTP_403_FORBIDDEN


def test_destroy__starter_can_delete_no_completed_tasks__ok(
    api_client,
    mocker,
):
    # arrange
    account = create_test_account()
    template_owner = create_test_owner(account=account)
    template = create_test_template(
        template_owner,
        is_active=True,
        tasks_count=2,
        starter_can_delete=True,
    )
    starter_user = create_test_not_admin(account=account)
    TemplateOwner.objects.create(
        role=OwnerRole.STARTER,
        template=template,
        type=OwnerType.USER,
        user=starter_user,
        account=account,
    )
    workflow = create_test_workflow(template=template, user=starter_user)
    terminate_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowActionService.terminate_workflow',
    )
    api_client.token_authenticate(starter_user)

    # act
    response = api_client.delete(f'/workflows/{workflow.id}')

    # assert
    assert response.status_code == 204
    terminate_mock.assert_called_once_with()


def test_destroy__starter_can_delete_skipped_task__ok(
    api_client,
    mocker,
):
    # arrange
    account = create_test_account()
    template_owner = create_test_owner(account=account)
    template = create_test_template(
        template_owner,
        is_active=True,
        tasks_count=2,
        starter_can_delete=True,
    )
    starter_user = create_test_not_admin(account=account)
    TemplateOwner.objects.create(
        role=OwnerRole.STARTER,
        template=template,
        type=OwnerType.USER,
        user=starter_user,
        account=account,
    )
    workflow = create_test_workflow(template=template, user=starter_user)
    workflow.tasks.filter(number=1).update(status=TaskStatus.SKIPPED)
    terminate_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowActionService.terminate_workflow',
    )
    api_client.token_authenticate(starter_user)

    # act
    response = api_client.delete(f'/workflows/{workflow.id}')

    # assert
    assert response.status_code == 204
    terminate_mock.assert_called_once_with()


def test_destroy__starter_can_delete_disabled__permission_denied(
    api_client,
    mocker,
):
    # arrange
    account = create_test_account()
    template_owner = create_test_owner(account=account)
    template = create_test_template(
        template_owner,
        is_active=True,
        tasks_count=2,
        starter_can_delete=False,
    )
    starter_user = create_test_not_admin(account=account)
    TemplateOwner.objects.create(
        role=OwnerRole.STARTER,
        template=template,
        type=OwnerType.USER,
        user=starter_user,
        account=account,
    )
    workflow = create_test_workflow(template=template, user=starter_user)
    terminate_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowActionService.terminate_workflow',
    )
    api_client.token_authenticate(starter_user)

    # act
    response = api_client.delete(f'/workflows/{workflow.id}')

    # assert
    assert response.status_code == 403
    assert response.data['detail'] == MSG_PW_0092
    terminate_mock.assert_not_called()


def test_destroy__starter_can_delete_completed_task__permission_denied(
    api_client,
    mocker,
):
    # arrange
    account = create_test_account()
    template_owner = create_test_owner(account=account)
    template = create_test_template(
        template_owner,
        is_active=True,
        tasks_count=2,
        starter_can_delete=True,
    )
    starter_user = create_test_not_admin(account=account)
    TemplateOwner.objects.create(
        role=OwnerRole.STARTER,
        template=template,
        type=OwnerType.USER,
        user=starter_user,
        account=account,
    )
    workflow = create_test_workflow(template=template, user=starter_user)
    workflow.tasks.filter(number=1).update(status=TaskStatus.COMPLETED)
    terminate_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowActionService.terminate_workflow',
    )
    api_client.token_authenticate(starter_user)

    # act
    response = api_client.delete(f'/workflows/{workflow.id}')

    # assert
    assert response.status_code == 403
    assert response.data['detail'] == MSG_PW_0092
    terminate_mock.assert_not_called()


def test_destroy__starter_can_delete_not_workflow_starter__permission_denied(
    api_client,
    mocker,
):
    # arrange
    account = create_test_account()
    template_owner = create_test_owner(account=account)
    template = create_test_template(
        template_owner,
        is_active=True,
        tasks_count=2,
        starter_can_delete=True,
    )
    starter_user = create_test_not_admin(account=account)
    TemplateOwner.objects.create(
        role=OwnerRole.STARTER,
        template=template,
        type=OwnerType.USER,
        user=starter_user,
        account=account,
    )
    workflow = create_test_workflow(template=template, user=starter_user)
    another_starter = create_test_not_admin(
        account=starter_user.account,
        email='another@test.test',
    )
    TemplateOwner.objects.create(
        role=OwnerRole.STARTER,
        template=workflow.template,
        type=OwnerType.USER,
        user=another_starter,
        account=starter_user.account,
    )
    terminate_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowActionService.terminate_workflow',
    )
    api_client.token_authenticate(another_starter)

    # act
    response = api_client.delete(f'/workflows/{workflow.id}')

    # assert
    assert response.status_code == 403
    assert response.data['detail'] == MSG_PW_0092
    terminate_mock.assert_not_called()


def test_destroy__admin_owner_with_completed_task__ok(
    api_client,
    mocker,
):
    # arrange
    user = create_test_user(is_account_owner=False, is_admin=True)
    workflow = create_test_workflow(user, tasks_count=2)
    workflow.tasks.filter(number=1).update(status=TaskStatus.COMPLETED)
    terminate_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowActionService.terminate_workflow',
    )
    api_client.token_authenticate(user)

    # act
    response = api_client.delete(f'/workflows/{workflow.id}')

    # assert
    assert response.status_code == 204
    terminate_mock.assert_called_once_with()
