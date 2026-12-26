import pytest
from django.contrib.auth.models import Permission
from django.contrib.contenttypes.models import ContentType

from src.permissions.enums import PermissionSource
from src.permissions.models import (
    GroupObjectPermission,
    UserObjectPermission,
)
from src.processes.tests.fixtures import (
    create_test_account,
    create_test_admin,
    create_test_attachment,
    create_test_group,
    create_test_workflow,
)
from src.storage.enums import AccessType, SourceType
from src.storage.models import Attachment
from src.utils.validation import ErrorCode

pytestmark = pytest.mark.django_db


def test_list__all_fields__ok(settings, api_client):

    """ Response contains all attachment fields """

    # arrange
    settings.FILE_SERVICE_URL = 'https://example.com'
    account = create_test_account()
    user = create_test_admin(account=account)
    attachment = create_test_attachment(
        account=account,
        file_id='file_1',
        access_type=AccessType.ACCOUNT,
        source_type=SourceType.ACCOUNT,
    )
    api_client.token_authenticate(user)

    # act
    response = api_client.get('/attachments')

    # assert
    assert response.status_code == 200
    assert response.data['count'] == 1
    assert response.data['next'] is None
    assert response.data['previous'] is None
    assert len(response.data['results']) == 1
    data = response.data['results'][0]
    assert data['id'] == attachment.id
    assert data['file_id'] == 'file_1'
    assert data['url'] == 'https://example.com/file_1'
    assert data['access_type'] == AccessType.ACCOUNT
    assert data['source_type'] == SourceType.ACCOUNT


def test_list__account_attachments__ok(api_client):

    """ Attachment with account access of the user account """

    # arrange
    account = create_test_account()
    user = create_test_admin(account=account)
    attachment = create_test_attachment(
        account=account,
        access_type=AccessType.ACCOUNT,
        source_type=SourceType.ACCOUNT,
    )
    api_client.token_authenticate(user)

    # act
    response = api_client.get('/attachments')

    # assert
    assert response.status_code == 200
    assert response.data['count'] == 1
    assert response.data['results'][0]['id'] == attachment.id


def test_list__public_attachments__ok(api_client):

    """ Public attachment of another account """

    # arrange
    account = create_test_account()
    user = create_test_admin(account=account)
    account_2 = create_test_account()
    attachment = create_test_attachment(
        account=account_2,
        access_type=AccessType.PUBLIC,
        source_type=SourceType.ACCOUNT,
    )
    api_client.token_authenticate(user)

    # act
    response = api_client.get('/attachments')

    # assert
    assert response.status_code == 200
    assert response.data['count'] == 1
    assert response.data['results'][0]['id'] == attachment.id


def test_list__restricted_with_permission__ok(api_client):

    """ Restricted attachment with a user object permission """

    # arrange
    account = create_test_account()
    user = create_test_admin(account=account)
    attachment = create_test_attachment(
        account=account,
        access_type=AccessType.RESTRICTED,
        source_type=SourceType.ACCOUNT,
    )
    ctype = ContentType.objects.get_for_model(Attachment)
    permission = Permission.objects.get(
        content_type=ctype,
        codename='access_attachment',
    )
    UserObjectPermission.objects.create(
        user=user,
        permission=permission,
        content_type=ctype,
        object_pk=str(attachment.pk),
        source_type=PermissionSource.PERFORMER,
        source_id=0,
    )
    api_client.token_authenticate(user)

    # act
    response = api_client.get('/attachments')

    # assert
    assert response.status_code == 200
    assert response.data['count'] == 1
    assert response.data['results'][0]['id'] == attachment.id


def test_list__restricted_group_permission__ok(api_client):

    """ Restricted attachment with a permission of the user group """

    # arrange
    account = create_test_account()
    user = create_test_admin(account=account)
    group = create_test_group(account=account, users=[user])
    attachment = create_test_attachment(
        account=account,
        access_type=AccessType.RESTRICTED,
        source_type=SourceType.ACCOUNT,
    )
    ctype = ContentType.objects.get_for_model(Attachment)
    permission = Permission.objects.get(
        content_type=ctype,
        codename='access_attachment',
    )
    GroupObjectPermission.objects.create(
        group=group,
        permission=permission,
        content_type=ctype,
        object_pk=str(attachment.pk),
    )
    api_client.token_authenticate(user)

    # act
    response = api_client.get('/attachments')

    # assert
    assert response.status_code == 200
    assert response.data['count'] == 1
    assert response.data['results'][0]['id'] == attachment.id


def test_list__multiple_attachments__ok(api_client):

    """ Attachments are ordered by id descending """

    # arrange
    account = create_test_account()
    user = create_test_admin(account=account)
    attachment_1 = create_test_attachment(
        account=account,
        file_id='file_1',
        access_type=AccessType.ACCOUNT,
        source_type=SourceType.ACCOUNT,
    )
    attachment_2 = create_test_attachment(
        account=account,
        file_id='file_2',
        access_type=AccessType.PUBLIC,
        source_type=SourceType.ACCOUNT,
    )
    api_client.token_authenticate(user)

    # act
    response = api_client.get('/attachments')

    # assert
    assert response.status_code == 200
    assert response.data['count'] == 2
    assert response.data['results'][0]['id'] == attachment_2.id
    assert response.data['results'][1]['id'] == attachment_1.id


def test_list__duplicate_file_id__ok(api_client):

    """ Attachments with the same file id are returned once """

    # arrange
    account = create_test_account()
    user = create_test_admin(account=account)
    workflow = create_test_workflow(user=user, tasks_count=2)
    create_test_attachment(
        account=account,
        file_id='file_1',
        task=workflow.tasks.get(number=1),
        access_type=AccessType.ACCOUNT,
    )
    attachment_2 = create_test_attachment(
        account=account,
        file_id='file_1',
        task=workflow.tasks.get(number=2),
        access_type=AccessType.ACCOUNT,
    )
    api_client.token_authenticate(user)

    # act
    response = api_client.get('/attachments')

    # assert
    assert response.status_code == 200
    assert response.data['count'] == 1
    assert len(response.data['results']) == 1
    assert response.data['results'][0]['id'] == attachment_2.id


def test_list__pagination__ok(api_client):

    """ Pagination with limit and offset """

    # arrange
    account = create_test_account()
    user = create_test_admin(account=account)
    create_test_attachment(
        account=account,
        file_id='file_1',
        access_type=AccessType.ACCOUNT,
        source_type=SourceType.ACCOUNT,
    )
    attachment_2 = create_test_attachment(
        account=account,
        file_id='file_2',
        access_type=AccessType.ACCOUNT,
        source_type=SourceType.ACCOUNT,
    )
    attachment_3 = create_test_attachment(
        account=account,
        file_id='file_3',
        access_type=AccessType.ACCOUNT,
        source_type=SourceType.ACCOUNT,
    )
    create_test_attachment(
        account=account,
        file_id='file_4',
        access_type=AccessType.ACCOUNT,
        source_type=SourceType.ACCOUNT,
    )
    api_client.token_authenticate(user)

    # act
    response = api_client.get('/attachments?limit=2&offset=1')

    # assert
    assert response.status_code == 200
    assert response.data['count'] == 4
    assert len(response.data['results']) == 2
    assert response.data['results'][0]['id'] == attachment_3.id
    assert response.data['results'][1]['id'] == attachment_2.id


def test_list__offset_beyond_count__ok(api_client):

    """ Offset is greater than the number of attachments """

    # arrange
    account = create_test_account()
    user = create_test_admin(account=account)
    create_test_attachment(
        account=account,
        access_type=AccessType.ACCOUNT,
        source_type=SourceType.ACCOUNT,
    )
    api_client.token_authenticate(user)

    # act
    response = api_client.get('/attachments?offset=5')

    # assert
    assert response.status_code == 200
    assert response.data['count'] == 1
    assert response.data['results'] == []


def test_list__empty__ok(api_client):

    """ User has no accessible attachments """

    # arrange
    account = create_test_account()
    user = create_test_admin(account=account)
    api_client.token_authenticate(user)

    # act
    response = api_client.get('/attachments')

    # assert
    assert response.status_code == 200
    assert response.data['count'] == 0
    assert response.data['results'] == []


def test_list__restricted_no_permission__ok(api_client):

    """ Restricted attachment without permissions is hidden """

    # arrange
    account = create_test_account()
    user = create_test_admin(account=account)
    create_test_attachment(
        account=account,
        access_type=AccessType.RESTRICTED,
        source_type=SourceType.ACCOUNT,
    )
    api_client.token_authenticate(user)

    # act
    response = api_client.get('/attachments')

    # assert
    assert response.status_code == 200
    assert response.data['count'] == 0
    assert response.data['results'] == []


def test_list__different_account__not_visible(api_client):

    """ Attachment with account access of another account is hidden """

    # arrange
    account = create_test_account()
    user = create_test_admin(account=account)
    account_2 = create_test_account()
    create_test_attachment(
        account=account_2,
        access_type=AccessType.ACCOUNT,
        source_type=SourceType.ACCOUNT,
    )
    api_client.token_authenticate(user)

    # act
    response = api_client.get('/attachments')

    # assert
    assert response.status_code == 200
    assert response.data['count'] == 0
    assert response.data['results'] == []


def test_list__soft_deleted__not_visible(api_client):

    """ Deleted attachment is hidden """

    # arrange
    account = create_test_account()
    user = create_test_admin(account=account)
    attachment = create_test_attachment(
        account=account,
        access_type=AccessType.ACCOUNT,
        source_type=SourceType.ACCOUNT,
    )
    attachment.is_deleted = True
    attachment.save()
    api_client.token_authenticate(user)

    # act
    response = api_client.get('/attachments')

    # assert
    assert response.status_code == 200
    assert response.data['count'] == 0
    assert response.data['results'] == []


def test_list__not_authenticated__unauthorized(api_client):

    """ Request without a token """

    # act
    response = api_client.get('/attachments')

    # assert
    assert response.status_code == 401


def test_list__negative_limit__validation_error(api_client):

    """ Limit is negative """

    # arrange
    account = create_test_account()
    user = create_test_admin(account=account)
    api_client.token_authenticate(user)

    # act
    response = api_client.get('/attachments?limit=-1')

    # assert
    assert response.status_code == 400
    assert response.data['code'] == ErrorCode.VALIDATION_ERROR
    assert response.data['message'] == (
        'Ensure this value is greater than or equal to 0.'
    )
    assert response.data['details']['name'] == 'limit'


def test_list__limit_above_max__validation_error(api_client):

    """ Limit is greater than the maximum """

    # arrange
    account = create_test_account()
    user = create_test_admin(account=account)
    api_client.token_authenticate(user)

    # act
    response = api_client.get('/attachments?limit=1001')

    # assert
    assert response.status_code == 400
    assert response.data['code'] == ErrorCode.VALIDATION_ERROR
    assert response.data['message'] == (
        'Ensure this value is less than or equal to 1000.'
    )
    assert response.data['details']['name'] == 'limit'


def test_list__negative_offset__validation_error(api_client):

    """ Offset is negative """

    # arrange
    account = create_test_account()
    user = create_test_admin(account=account)
    api_client.token_authenticate(user)

    # act
    response = api_client.get('/attachments?offset=-1')

    # assert
    assert response.status_code == 400
    assert response.data['code'] == ErrorCode.VALIDATION_ERROR
    assert response.data['message'] == (
        'Ensure this value is greater than or equal to 0.'
    )
    assert response.data['details']['name'] == 'offset'
