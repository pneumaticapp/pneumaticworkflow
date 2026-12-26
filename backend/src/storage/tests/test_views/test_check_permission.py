import pytest

from src.authentication.enums import AuthTokenType
from src.authentication.services.guest_auth import GuestJWTAuthService
from src.processes.models.workflows.task import TaskPerformer
from src.processes.tests.fixtures import (
    create_test_account,
    create_test_admin,
    create_test_guest,
    create_test_owner,
    create_test_template,
    create_test_workflow,
)
from src.storage.services.attachments import AttachmentService
from src.utils.validation import ErrorCode

pytestmark = pytest.mark.django_db


def test_check_permission__has_permission__ok(mocker, api_client):

    """ User has access to the file """

    # arrange
    account = create_test_account()
    user = create_test_admin(account=account)
    file_id = 'file_1'
    attachment_service_init_mock = mocker.patch.object(
        AttachmentService,
        attribute='__init__',
        return_value=None,
    )
    check_user_permission_mock = mocker.patch(
        'src.storage.views.AttachmentService.check_user_permission',
        return_value=True,
    )
    api_client.token_authenticate(user)

    # act
    response = api_client.post(
        path='/attachments/check-permission',
        data={'file_id': file_id},
    )

    # assert
    assert response.status_code == 204
    assert response.data is None
    attachment_service_init_mock.assert_called_once_with(user=user)
    check_user_permission_mock.assert_called_once_with(
        user_id=user.id,
        account_id=account.id,
        file_id=file_id,
        public_template=None,
    )


def test_check_permission__file_id_with_spaces__ok(mocker, api_client):

    """ File id is stripped """

    # arrange
    account = create_test_account()
    user = create_test_admin(account=account)
    attachment_service_init_mock = mocker.patch.object(
        AttachmentService,
        attribute='__init__',
        return_value=None,
    )
    check_user_permission_mock = mocker.patch(
        'src.storage.views.AttachmentService.check_user_permission',
        return_value=True,
    )
    api_client.token_authenticate(user)

    # act
    response = api_client.post(
        path='/attachments/check-permission',
        data={'file_id': '  file_1  '},
    )

    # assert
    assert response.status_code == 204
    attachment_service_init_mock.assert_called_once_with(user=user)
    check_user_permission_mock.assert_called_once_with(
        user_id=user.id,
        account_id=account.id,
        file_id='file_1',
        public_template=None,
    )


def test_check_permission__api_key_form_data__ok(mocker, api_client):

    """ Form data with API key and request logging enabled """

    # arrange
    account = create_test_account(log_api_requests=True)
    user = create_test_admin(account=account)
    attachment_service_init_mock = mocker.patch.object(
        AttachmentService,
        attribute='__init__',
        return_value=None,
    )
    check_user_permission_mock = mocker.patch(
        'src.storage.views.AttachmentService.check_user_permission',
        return_value=True,
    )
    api_client.token_authenticate(user, token_type=AuthTokenType.API)

    # act
    response = api_client.post(
        path='/attachments/check-permission',
        data='file_id=file_1',
        content_type='application/x-www-form-urlencoded',
    )

    # assert
    assert response.status_code == 204
    assert response.data is None
    attachment_service_init_mock.assert_called_once_with(user=user)
    check_user_permission_mock.assert_called_once_with(
        user_id=user.id,
        account_id=account.id,
        file_id='file_1',
        public_template=None,
    )


def test_check_permission__guest__ok(mocker, api_client):

    """ Guest has access to the file """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    guest = create_test_guest(account=account)
    TaskPerformer.objects.create(task_id=task.id, user_id=guest.id)
    str_token = GuestJWTAuthService.get_str_token(
        task_id=task.id,
        user_id=guest.id,
        account_id=account.id,
    )
    file_id = 'file_1'
    attachment_service_init_mock = mocker.patch.object(
        AttachmentService,
        attribute='__init__',
        return_value=None,
    )
    check_user_permission_mock = mocker.patch(
        'src.storage.views.AttachmentService.check_user_permission',
        return_value=True,
    )

    # act
    response = api_client.post(
        path='/attachments/check-permission',
        data={'file_id': file_id},
        **{'X-Guest-Authorization': str_token},
    )

    # assert
    assert response.status_code == 204
    assert response.data is None
    attachment_service_init_mock.assert_called_once_with(user=guest)
    check_user_permission_mock.assert_called_once_with(
        user_id=guest.id,
        account_id=account.id,
        file_id=file_id,
        public_template=None,
    )


def test_check_permission__public_template__ok(mocker, api_client):

    """ Anonymous request with a public template token """

    # arrange
    account = create_test_account()
    user = create_test_admin(account=account)
    template = create_test_template(
        user=user,
        is_active=True,
        is_public=True,
    )
    file_id = 'file_1'
    attachment_service_init_mock = mocker.patch.object(
        AttachmentService,
        attribute='__init__',
        return_value=None,
    )
    check_user_permission_mock = mocker.patch(
        'src.storage.views.AttachmentService.check_user_permission',
        return_value=True,
    )

    # act
    response = api_client.post(
        path='/attachments/check-permission',
        data={'file_id': file_id},
        HTTP_X_PUBLIC_AUTHORIZATION=f'Token {template.public_id}',
    )

    # assert
    assert response.status_code == 204
    assert response.data is None
    attachment_service_init_mock.assert_called_once_with(user=None)
    check_user_permission_mock.assert_called_once_with(
        user_id=None,
        account_id=account.id,
        file_id=file_id,
        public_template=template,
    )


def test_check_permission__no_permission__forbidden(mocker, api_client):

    """ User has no access to the file """

    # arrange
    account = create_test_account()
    user = create_test_admin(account=account)
    file_id = 'file_1'
    attachment_service_init_mock = mocker.patch.object(
        AttachmentService,
        attribute='__init__',
        return_value=None,
    )
    check_user_permission_mock = mocker.patch(
        'src.storage.views.AttachmentService.check_user_permission',
        return_value=False,
    )
    api_client.token_authenticate(user)

    # act
    response = api_client.post(
        path='/attachments/check-permission',
        data={'file_id': file_id},
    )

    # assert
    assert response.status_code == 403
    assert response.data is None
    attachment_service_init_mock.assert_called_once_with(user=user)
    check_user_permission_mock.assert_called_once_with(
        user_id=user.id,
        account_id=account.id,
        file_id=file_id,
        public_template=None,
    )


def test_check_permission__not_authenticated__unauthorized(
    mocker,
    api_client,
):

    """ Request without a token and a public template """

    # arrange
    attachment_service_init_mock = mocker.patch.object(
        AttachmentService,
        attribute='__init__',
        return_value=None,
    )
    check_user_permission_mock = mocker.patch(
        'src.storage.views.AttachmentService.check_user_permission',
    )

    # act
    response = api_client.post(
        path='/attachments/check-permission',
        data={'file_id': 'file_1'},
    )

    # assert
    assert response.status_code == 401
    attachment_service_init_mock.assert_not_called()
    check_user_permission_mock.assert_not_called()


def test_check_permission__missing_file_id__validation_error(
    mocker,
    api_client,
):

    """ Request without file id """

    # arrange
    account = create_test_account()
    user = create_test_admin(account=account)
    attachment_service_init_mock = mocker.patch.object(
        AttachmentService,
        attribute='__init__',
        return_value=None,
    )
    check_user_permission_mock = mocker.patch(
        'src.storage.views.AttachmentService.check_user_permission',
    )
    api_client.token_authenticate(user)

    # act
    response = api_client.post(
        path='/attachments/check-permission',
        data={},
    )

    # assert
    assert response.status_code == 400
    assert response.data['code'] == ErrorCode.VALIDATION_ERROR
    assert response.data['message'] == 'This field is required.'
    assert response.data['details']['name'] == 'file_id'
    attachment_service_init_mock.assert_not_called()
    check_user_permission_mock.assert_not_called()


def test_check_permission__blank_file_id__validation_error(
    mocker,
    api_client,
):

    """ File id is an empty string """

    # arrange
    account = create_test_account()
    user = create_test_admin(account=account)
    attachment_service_init_mock = mocker.patch.object(
        AttachmentService,
        attribute='__init__',
        return_value=None,
    )
    check_user_permission_mock = mocker.patch(
        'src.storage.views.AttachmentService.check_user_permission',
    )
    api_client.token_authenticate(user)

    # act
    response = api_client.post(
        path='/attachments/check-permission',
        data={'file_id': ''},
    )

    # assert
    assert response.status_code == 400
    assert response.data['code'] == ErrorCode.VALIDATION_ERROR
    assert response.data['message'] == 'This field may not be blank.'
    assert response.data['details']['name'] == 'file_id'
    attachment_service_init_mock.assert_not_called()
    check_user_permission_mock.assert_not_called()


def test_check_permission__whitespace_file_id__validation_error(
    mocker,
    api_client,
):

    """ File id contains only spaces """

    # arrange
    account = create_test_account()
    user = create_test_admin(account=account)
    attachment_service_init_mock = mocker.patch.object(
        AttachmentService,
        attribute='__init__',
        return_value=None,
    )
    check_user_permission_mock = mocker.patch(
        'src.storage.views.AttachmentService.check_user_permission',
    )
    api_client.token_authenticate(user)

    # act
    response = api_client.post(
        path='/attachments/check-permission',
        data={'file_id': '   '},
    )

    # assert
    assert response.status_code == 400
    assert response.data['code'] == ErrorCode.VALIDATION_ERROR
    assert response.data['message'] == 'This field may not be blank.'
    assert response.data['details']['name'] == 'file_id'
    attachment_service_init_mock.assert_not_called()
    check_user_permission_mock.assert_not_called()


def test_check_permission__file_id_too_long__validation_error(
    mocker,
    api_client,
):

    """ File id is longer than 512 characters """

    # arrange
    account = create_test_account()
    user = create_test_admin(account=account)
    file_id = 'a' * 513
    attachment_service_init_mock = mocker.patch.object(
        AttachmentService,
        attribute='__init__',
        return_value=None,
    )
    check_user_permission_mock = mocker.patch(
        'src.storage.views.AttachmentService.check_user_permission',
    )
    api_client.token_authenticate(user)

    # act
    response = api_client.post(
        path='/attachments/check-permission',
        data={'file_id': file_id},
    )

    # assert
    assert response.status_code == 400
    assert response.data['code'] == ErrorCode.VALIDATION_ERROR
    assert response.data['message'] == (
        'Ensure this field has no more than 512 characters.'
    )
    assert response.data['details']['name'] == 'file_id'
    attachment_service_init_mock.assert_not_called()
    check_user_permission_mock.assert_not_called()
