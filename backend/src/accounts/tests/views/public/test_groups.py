import pytest

from src.accounts.enums import UserGroupType
from src.authentication.tokens import (
    EmbedToken,
    PublicToken,
)
from src.processes.tests.fixtures import (
    create_test_account,
    create_test_group,
    create_test_owner,
    create_test_template,
)

pytestmark = pytest.mark.django_db


class TestPublicGroupsViewSet:

    def test_list__ok(self, api_client, mocker):

        # arrange
        account = create_test_account()
        owner = create_test_owner(account=account)
        group = create_test_group(
            account=account,
            name='Sales',
            photo='https://example.com/photo.png',
        )
        template = create_test_template(
            user=owner,
            is_public=True,
        )
        auth_header_value = f'Token {template.public_id}'
        token = PublicToken(template.public_id)
        mocker.patch(
            'src.authentication.services.public_auth.'
            'PublicAuthService.get_token',
            return_value=token,
        )
        mocker.patch(
            'src.authentication.services.public_auth.'
            'PublicAuthService.get_template',
            return_value=template,
        )

        # act
        response = api_client.get(
            '/accounts/public/groups',
            **{'X-Public-Authorization': auth_header_value},
        )

        # assert
        assert response.status_code == 200
        assert len(response.data) == 1
        assert response.data[0]['id'] == group.id
        assert response.data[0]['name'] == 'Sales'
        assert response.data[0]['photo'] == (
            'https://example.com/photo.png'
        )
        assert response.data[0]['type'] == UserGroupType.REGULAR
        assert set(response.data[0].keys()) == {
            'id', 'name', 'photo', 'type',
        }

    def test_list__embed_token__ok(self, api_client, mocker):

        # arrange
        account = create_test_account()
        owner = create_test_owner(account=account)
        group = create_test_group(
            account=account,
            name='Support',
        )
        template = create_test_template(
            user=owner,
            is_embedded=True,
        )
        auth_header_value = f'Token {template.embed_id}'
        token = EmbedToken(template.embed_id)
        mocker.patch(
            'src.authentication.services.public_auth.'
            'PublicAuthService.get_token',
            return_value=token,
        )
        mocker.patch(
            'src.authentication.services.public_auth.'
            'PublicAuthService.get_template',
            return_value=template,
        )

        # act
        response = api_client.get(
            '/accounts/public/groups',
            **{'X-Public-Authorization': auth_header_value},
        )

        # assert
        assert response.status_code == 200
        assert len(response.data) == 1
        assert response.data[0]['id'] == group.id
        assert response.data[0]['name'] == 'Support'

    def test_list__excludes_personal__ok(
        self, api_client, mocker,
    ):

        # arrange
        account = create_test_account()
        owner = create_test_owner(account=account)
        create_test_group(
            account=account,
            name='Regular group',
        )
        create_test_group(
            account=account,
            name='Personal group',
            type_=UserGroupType.PERSONAL,
        )
        template = create_test_template(
            user=owner,
            is_public=True,
        )
        auth_header_value = f'Token {template.public_id}'
        token = PublicToken(template.public_id)
        mocker.patch(
            'src.authentication.services.public_auth.'
            'PublicAuthService.get_token',
            return_value=token,
        )
        mocker.patch(
            'src.authentication.services.public_auth.'
            'PublicAuthService.get_template',
            return_value=template,
        )

        # act
        response = api_client.get(
            '/accounts/public/groups',
            **{'X-Public-Authorization': auth_header_value},
        )

        # assert
        assert response.status_code == 200
        assert len(response.data) == 1
        assert response.data[0]['name'] == 'Regular group'

    def test_list__excludes_deleted__ok(
        self, api_client, mocker,
    ):

        # arrange
        account = create_test_account()
        owner = create_test_owner(account=account)
        create_test_group(
            account=account,
            name='Active group',
        )
        deleted_group = create_test_group(
            account=account,
            name='Deleted group',
        )
        deleted_group.is_deleted = True
        deleted_group.save()
        template = create_test_template(
            user=owner,
            is_public=True,
        )
        auth_header_value = f'Token {template.public_id}'
        token = PublicToken(template.public_id)
        mocker.patch(
            'src.authentication.services.public_auth.'
            'PublicAuthService.get_token',
            return_value=token,
        )
        mocker.patch(
            'src.authentication.services.public_auth.'
            'PublicAuthService.get_template',
            return_value=template,
        )

        # act
        response = api_client.get(
            '/accounts/public/groups',
            **{'X-Public-Authorization': auth_header_value},
        )

        # assert
        assert response.status_code == 200
        assert len(response.data) == 1
        assert response.data[0]['name'] == 'Active group'

    def test_list__ordering_name__ok(
        self, api_client, mocker,
    ):

        # arrange
        account = create_test_account()
        owner = create_test_owner(account=account)
        create_test_group(account=account, name='Zebra')
        create_test_group(account=account, name='Alpha')
        template = create_test_template(
            user=owner,
            is_public=True,
        )
        auth_header_value = f'Token {template.public_id}'
        token = PublicToken(template.public_id)
        mocker.patch(
            'src.authentication.services.public_auth.'
            'PublicAuthService.get_token',
            return_value=token,
        )
        mocker.patch(
            'src.authentication.services.public_auth.'
            'PublicAuthService.get_template',
            return_value=template,
        )

        # act
        response = api_client.get(
            '/accounts/public/groups?ordering=name',
            **{'X-Public-Authorization': auth_header_value},
        )

        # assert
        assert response.status_code == 200
        assert len(response.data) == 2
        assert response.data[0]['name'] == 'Alpha'
        assert response.data[1]['name'] == 'Zebra'

    def test_list__ordering_name_desc__ok(
        self, api_client, mocker,
    ):

        # arrange
        account = create_test_account()
        owner = create_test_owner(account=account)
        create_test_group(account=account, name='Alpha')
        create_test_group(account=account, name='Zebra')
        template = create_test_template(
            user=owner,
            is_public=True,
        )
        auth_header_value = f'Token {template.public_id}'
        token = PublicToken(template.public_id)
        mocker.patch(
            'src.authentication.services.public_auth.'
            'PublicAuthService.get_token',
            return_value=token,
        )
        mocker.patch(
            'src.authentication.services.public_auth.'
            'PublicAuthService.get_template',
            return_value=template,
        )

        # act
        response = api_client.get(
            '/accounts/public/groups?ordering=-name',
            **{'X-Public-Authorization': auth_header_value},
        )

        # assert
        assert response.status_code == 200
        assert len(response.data) == 2
        assert response.data[0]['name'] == 'Zebra'
        assert response.data[1]['name'] == 'Alpha'

    def test_list__another_account_not_leaked__ok(
        self, api_client, mocker,
    ):

        # arrange
        account = create_test_account()
        owner = create_test_owner(account=account)
        create_test_group(account=account, name='Our group')

        another_account = create_test_account()
        create_test_group(
            account=another_account,
            name='Foreign group',
        )

        template = create_test_template(
            user=owner,
            is_public=True,
        )
        auth_header_value = f'Token {template.public_id}'
        token = PublicToken(template.public_id)
        mocker.patch(
            'src.authentication.services.public_auth.'
            'PublicAuthService.get_token',
            return_value=token,
        )
        mocker.patch(
            'src.authentication.services.public_auth.'
            'PublicAuthService.get_template',
            return_value=template,
        )

        # act
        response = api_client.get(
            '/accounts/public/groups',
            **{'X-Public-Authorization': auth_header_value},
        )

        # assert
        assert response.status_code == 200
        assert len(response.data) == 1
        assert response.data[0]['name'] == 'Our group'

    def test_list__empty__ok(
        self, api_client, mocker,
    ):

        # arrange
        account = create_test_account()
        owner = create_test_owner(account=account)
        template = create_test_template(
            user=owner,
            is_public=True,
        )
        auth_header_value = f'Token {template.public_id}'
        token = PublicToken(template.public_id)
        mocker.patch(
            'src.authentication.services.public_auth.'
            'PublicAuthService.get_token',
            return_value=token,
        )
        mocker.patch(
            'src.authentication.services.public_auth.'
            'PublicAuthService.get_template',
            return_value=template,
        )

        # act
        response = api_client.get(
            '/accounts/public/groups',
            **{'X-Public-Authorization': auth_header_value},
        )

        # assert
        assert response.status_code == 200
        assert len(response.data) == 0

    def test_list__paginated__ok(
        self, api_client, mocker,
    ):

        # arrange
        account = create_test_account()
        owner = create_test_owner(account=account)
        create_test_group(account=account, name='Alpha')
        create_test_group(account=account, name='Beta')
        create_test_group(account=account, name='Gamma')
        template = create_test_template(
            user=owner,
            is_public=True,
        )
        auth_header_value = f'Token {template.public_id}'
        token = PublicToken(template.public_id)
        mocker.patch(
            'src.authentication.services.public_auth.'
            'PublicAuthService.get_token',
            return_value=token,
        )
        mocker.patch(
            'src.authentication.services.public_auth.'
            'PublicAuthService.get_template',
            return_value=template,
        )

        # act
        response = api_client.get(
            '/accounts/public/groups?limit=2&offset=0',
            **{'X-Public-Authorization': auth_header_value},
        )

        # assert
        assert response.status_code == 200
        assert response.data['count'] == 3
        assert len(response.data['results']) == 2
        assert response.data['results'][0]['name'] == 'Alpha'
        assert response.data['results'][1]['name'] == 'Beta'
        assert response.data['next'] is not None
        assert response.data['previous'] is None

    def test_list__no_token__unauthorized(
        self, api_client, mocker,
    ):

        # arrange
        mocker.patch(
            'src.authentication.services.public_auth.'
            'PublicAuthService.get_token',
            return_value=None,
        )
        mocker.patch(
            'src.authentication.services.public_auth.'
            'PublicAuthService.get_template',
            return_value=None,
        )

        # act
        response = api_client.get(
            '/accounts/public/groups',
        )

        # assert
        assert response.status_code == 401

    def test_list__invalid_token__unauthorized(
        self, api_client, mocker,
    ):

        # arrange
        get_template_mock = mocker.patch(
            'src.authentication.services.public_auth.'
            'PublicAuthService.get_template',
            return_value=None,
        )

        # act
        response = api_client.get(
            '/accounts/public/groups',
            **{'X-Public-Authorization': 'Token invalid'},
        )

        # assert
        assert response.status_code == 401
        get_template_mock.assert_not_called()

    def test_list__not_public_template__unauthorized(
        self, api_client, mocker,
    ):

        # arrange
        account = create_test_account()
        owner = create_test_owner(account=account)
        template = create_test_template(
            user=owner,
            is_public=False,
        )
        auth_header_value = f'Token {template.public_id}'
        token = PublicToken(template.public_id)
        mocker.patch(
            'src.authentication.services.public_auth.'
            'PublicAuthService.get_token',
            return_value=token,
        )
        mocker.patch(
            'src.authentication.services.public_auth.'
            'PublicAuthService.get_template',
            return_value=None,
        )

        # act
        response = api_client.get(
            '/accounts/public/groups',
            **{'X-Public-Authorization': auth_header_value},
        )

        # assert
        assert response.status_code == 401

    def test_list__user_token__unauthorized(
        self, api_client,
    ):

        # arrange
        account = create_test_account()
        owner = create_test_owner(account=account)
        create_test_group(account=account, name='Sales')
        create_test_template(
            user=owner,
            is_public=True,
        )
        api_client.token_authenticate(user=owner)

        # act
        response = api_client.get(
            '/accounts/public/groups',
        )

        # assert
        assert response.status_code in (401, 403)

    def test_list__default_ordering__ok(
        self, api_client, mocker,
    ):

        # arrange
        account = create_test_account()
        owner = create_test_owner(account=account)
        create_test_group(account=account, name='Zebra')
        create_test_group(account=account, name='Alpha')
        create_test_group(account=account, name='Mango')
        template = create_test_template(
            user=owner,
            is_public=True,
        )
        auth_header_value = f'Token {template.public_id}'
        token = PublicToken(template.public_id)
        mocker.patch(
            'src.authentication.services.public_auth.'
            'PublicAuthService.get_token',
            return_value=token,
        )
        mocker.patch(
            'src.authentication.services.public_auth.'
            'PublicAuthService.get_template',
            return_value=template,
        )

        # act
        response = api_client.get(
            '/accounts/public/groups',
            **{'X-Public-Authorization': auth_header_value},
        )

        # assert
        assert response.status_code == 200
        assert len(response.data) == 3
        assert response.data[0]['name'] == 'Alpha'
        assert response.data[1]['name'] == 'Mango'
        assert response.data[2]['name'] == 'Zebra'
