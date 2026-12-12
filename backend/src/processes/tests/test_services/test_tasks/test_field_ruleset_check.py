from datetime import datetime
from datetime import timezone as dt_timezone
from decimal import Decimal
import pytest
from django.contrib.auth import get_user_model

from src.processes.enums import (
    FieldRuleOperator,
    FieldRuleType,
    FieldRuleValueType,
    FieldType,
)
from src.storage.enums import AccessType, SourceType
from src.storage.models import Attachment
from src.processes.messages.workflow import (
    MSG_PW_0096,
)
from src.processes.models.workflows.fields import (
    FieldRuleGroupAnd,
    FieldRuleGroupOr,
    FieldRuleSet,
    TaskField,
)
from src.processes.services.exceptions import (
    FieldRuleCheckServiceException,
)
from src.processes.services.tasks.fields.field_ruleset_check import (
    FieldRuleCheckService,
    FieldRuleOperations,
)
from src.processes.services.workflow_action import (
    WorkflowActionService,
)
from src.processes.tests.fixtures import (
    create_test_account,
    create_test_owner,
    create_test_workflow,
)

UserModel = get_user_model()
pytestmark = pytest.mark.django_db


def field_map(*fields):
    return {field.api_name: field for field in fields}


class TestFieldRuleOperations:

    def test_equal(self):
        assert FieldRuleOperations.equal('abc', 'abc') is True
        assert FieldRuleOperations.equal('abc', 'def') is False
        assert FieldRuleOperations.equal(10, 10) is True
        assert FieldRuleOperations.equal(None, None) is True
        assert FieldRuleOperations.equal('abc', None) is False

    def test_not_equal(self):
        assert FieldRuleOperations.not_equal('abc', 'def') is True
        assert FieldRuleOperations.not_equal('abc', 'abc') is False

    def test_greater_than(self):
        assert FieldRuleOperations.greater_than(10, 5) is True
        assert FieldRuleOperations.greater_than(5, 10) is False
        assert FieldRuleOperations.greater_than(5, 5) is False
        assert FieldRuleOperations.greater_than(None, 5) is False
        assert FieldRuleOperations.greater_than(5, None) is False
        assert FieldRuleOperations.greater_than('abc', 5) is False

    def test_less_than(self):
        assert FieldRuleOperations.less_than(5, 10) is True
        assert FieldRuleOperations.less_than(10, 5) is False
        assert FieldRuleOperations.less_than(5, 5) is False
        assert FieldRuleOperations.less_than(None, 5) is False
        assert FieldRuleOperations.less_than(5, None) is False
        assert FieldRuleOperations.less_than('abc', 5) is False

    def test_exists(self):
        assert FieldRuleOperations.exists('value') is True
        assert FieldRuleOperations.exists(0) is True
        assert FieldRuleOperations.exists(Decimal(0)) is True
        assert FieldRuleOperations.exists('') is False
        assert FieldRuleOperations.exists(None) is False
        assert FieldRuleOperations.exists([]) is False
        assert FieldRuleOperations.exists(['item']) is True

    def test_not_exists(self):
        assert FieldRuleOperations.not_exists(None) is True
        assert FieldRuleOperations.not_exists('') is True
        assert FieldRuleOperations.not_exists('val') is False
        assert FieldRuleOperations.not_exists(0) is False

    def test_contains(self):
        assert FieldRuleOperations.contains('hello world', 'world') is True
        assert FieldRuleOperations.contains('hello world', 'xyz') is False
        assert FieldRuleOperations.contains(['a', 'b'], 'a') is True
        assert FieldRuleOperations.contains(['a', 'b'], 'c') is False
        assert FieldRuleOperations.contains(None, 'a') is False
        assert FieldRuleOperations.contains('abc', None) is False
        assert FieldRuleOperations.contains('abc', '') is False

    def test_not_contains(self):
        assert FieldRuleOperations.not_contains('hello', 'xyz') is True
        assert FieldRuleOperations.not_contains('hello', 'ell') is False
        assert FieldRuleOperations.not_contains(['a'], 'b') is True
        assert FieldRuleOperations.not_contains(None, 'a') is False
        assert FieldRuleOperations.not_contains('abc', None) is False


class TestFieldRuleCheckService:

    def test_show_rule__satisfied__field_is_visible(self):
        # arrange
        account = create_test_account()
        user = create_test_owner(account=account)
        workflow = create_test_workflow(user=user, tasks_count=1)
        task = workflow.tasks.first()

        source_field = TaskField.objects.create(
            name='Source Field',
            api_name='source-field',
            type=FieldType.STRING,
            value='approved',
            workflow=workflow,
            task=task,
            account=account,
        )
        target_field = TaskField.objects.create(
            name='Target Field',
            api_name='target-field',
            type=FieldType.STRING,
            workflow=workflow,
            task=task,
            account=account,
            is_hidden=True,
        )
        ruleset = FieldRuleSet.objects.create(
            account=account,
            workflow=workflow,
            field=target_field,
            name='Show target',
            type=FieldRuleType.SHOW,
            order=1,
            api_name='ruleset-1',
        )
        group_or = FieldRuleGroupOr.objects.create(
            account=account,
            workflow=workflow,
            ruleset=ruleset,
            api_name='group-or-1',
        )
        FieldRuleGroupAnd.objects.create(
            account=account,
            workflow=workflow,
            group_or=group_or,
            field=source_field.api_name,
            operator=FieldRuleOperator.EQUAL,
            value='approved',
            api_name='group-and-1',
        )

        # act
        FieldRuleCheckService(ruleset.field, user.timezone).apply_rulesets(
            [ruleset],
            fields_by_api_name=field_map(source_field, target_field),
        )

        # assert
        assert target_field.is_hidden is False

    def test_show_rule__not_satisfied__field_is_hidden(self):
        # arrange
        account = create_test_account()
        user = create_test_owner(account=account)
        workflow = create_test_workflow(user=user, tasks_count=1)
        task = workflow.tasks.first()

        source_field = TaskField.objects.create(
            name='Source Field',
            api_name='source-field',
            type=FieldType.STRING,
            value='rejected',
            workflow=workflow,
            task=task,
            account=account,
        )
        target_field = TaskField.objects.create(
            name='Target Field',
            api_name='target-field',
            type=FieldType.STRING,
            workflow=workflow,
            task=task,
            account=account,
            is_hidden=False,
        )
        ruleset = FieldRuleSet.objects.create(
            account=account,
            workflow=workflow,
            field=target_field,
            name='Show target',
            type=FieldRuleType.SHOW,
            order=1,
            api_name='ruleset-1',
        )
        group_or = FieldRuleGroupOr.objects.create(
            account=account,
            workflow=workflow,
            ruleset=ruleset,
            api_name='group-or-1',
        )
        FieldRuleGroupAnd.objects.create(
            account=account,
            workflow=workflow,
            group_or=group_or,
            field=source_field.api_name,
            operator=FieldRuleOperator.EQUAL,
            value='approved',
            api_name='group-and-1',
        )

        # act
        FieldRuleCheckService(ruleset.field, user.timezone).apply_rulesets(
            [ruleset],
            fields_by_api_name=field_map(source_field, target_field),
        )

        # assert
        assert target_field.is_hidden is True

    def test_show_rule__empty_groups_and__field_is_visible(self):

        """ An OR group with no AND predicates shows the field. """

        # arrange
        account = create_test_account()
        user = create_test_owner(account=account)
        workflow = create_test_workflow(user=user, tasks_count=1)
        task = workflow.tasks.first()
        target_field = TaskField.objects.create(
            name='Target Field',
            api_name='target-field',
            type=FieldType.STRING,
            workflow=workflow,
            task=task,
            account=account,
            is_hidden=True,
        )
        ruleset = FieldRuleSet.objects.create(
            account=account,
            workflow=workflow,
            field=target_field,
            name='Show target',
            type=FieldRuleType.SHOW,
            order=1,
            api_name='ruleset-empty-and',
        )
        FieldRuleGroupOr.objects.create(
            account=account,
            workflow=workflow,
            ruleset=ruleset,
            api_name='group-or-empty-and',
        )

        # act
        FieldRuleCheckService(ruleset.field, user.timezone).apply_rulesets(
            [ruleset],
            fields_by_api_name=field_map(target_field),
        )

        # assert
        assert target_field.is_hidden is False

    def test_show_rule__empty_groups_or__field_is_visible(self):

        """ A show ruleset with no OR groups shows the field. """

        # arrange
        account = create_test_account()
        user = create_test_owner(account=account)
        workflow = create_test_workflow(user=user, tasks_count=1)
        task = workflow.tasks.first()
        target_field = TaskField.objects.create(
            name='Target Field',
            api_name='target-field',
            type=FieldType.STRING,
            workflow=workflow,
            task=task,
            account=account,
            is_hidden=True,
        )
        ruleset = FieldRuleSet.objects.create(
            account=account,
            workflow=workflow,
            field=target_field,
            name='Show target',
            type=FieldRuleType.SHOW,
            order=1,
            api_name='ruleset-empty-or',
        )

        # act
        FieldRuleCheckService(ruleset.field, user.timezone).apply_rulesets(
            [ruleset],
            fields_by_api_name=field_map(target_field),
        )

        # assert
        assert target_field.is_hidden is False

    def test_show_rule__multiple_rulesets__any_satisfied_shows_field(self):
        # arrange
        account = create_test_account()
        user = create_test_owner(account=account)
        workflow = create_test_workflow(user=user, tasks_count=1)
        task = workflow.tasks.first()

        source_1 = TaskField.objects.create(
            name='Source 1',
            api_name='source-1',
            type=FieldType.STRING,
            value='no',
            workflow=workflow,
            task=task,
            account=account,
        )
        source_2 = TaskField.objects.create(
            name='Source 2',
            api_name='source-2',
            type=FieldType.STRING,
            value='yes',
            workflow=workflow,
            task=task,
            account=account,
        )
        target_field = TaskField.objects.create(
            name='Target Field',
            api_name='target-field',
            type=FieldType.STRING,
            workflow=workflow,
            task=task,
            account=account,
            is_hidden=True,
        )

        ruleset_1 = FieldRuleSet.objects.create(
            account=account,
            workflow=workflow,
            field=target_field,
            name='Rule 1',
            type=FieldRuleType.SHOW,
            order=1,
            api_name='ruleset-1',
        )
        group_or_1 = FieldRuleGroupOr.objects.create(
            account=account,
            workflow=workflow,
            ruleset=ruleset_1,
            api_name='group-or-1',
        )
        FieldRuleGroupAnd.objects.create(
            account=account,
            workflow=workflow,
            group_or=group_or_1,
            field=source_1.api_name,
            operator=FieldRuleOperator.EQUAL,
            value='yes',
            api_name='group-and-1',
        )

        ruleset_2 = FieldRuleSet.objects.create(
            account=account,
            workflow=workflow,
            field=target_field,
            name='Rule 2',
            type=FieldRuleType.SHOW,
            order=2,
            api_name='ruleset-2',
        )
        group_or_2 = FieldRuleGroupOr.objects.create(
            account=account,
            workflow=workflow,
            ruleset=ruleset_2,
            api_name='group-or-2',
        )
        FieldRuleGroupAnd.objects.create(
            account=account,
            workflow=workflow,
            group_or=group_or_2,
            field=source_2.api_name,
            operator=FieldRuleOperator.EQUAL,
            value='yes',
            api_name='group-and-2',
        )

        # act
        FieldRuleCheckService(ruleset_1.field, user.timezone).apply_rulesets(
            [ruleset_1, ruleset_2],
            fields_by_api_name=field_map(
                source_1,
                source_2,
                target_field,
            ),
        )

        # assert
        assert target_field.is_hidden is False

    def test_show_rule__source_field_missing__field_is_hidden(self):
        # arrange
        account = create_test_account()
        user = create_test_owner(account=account)
        workflow = create_test_workflow(user=user, tasks_count=1)
        task = workflow.tasks.first()

        target_field = TaskField.objects.create(
            name='Target Field',
            api_name='target-field',
            type=FieldType.STRING,
            workflow=workflow,
            task=task,
            account=account,
            is_hidden=False,
        )
        ruleset = FieldRuleSet.objects.create(
            account=account,
            workflow=workflow,
            field=target_field,
            name='Rule with missing source',
            type=FieldRuleType.SHOW,
            order=1,
            api_name='ruleset-missing-src',
        )
        group_or = FieldRuleGroupOr.objects.create(
            account=account,
            workflow=workflow,
            ruleset=ruleset,
            api_name='group-or-ms',
        )
        FieldRuleGroupAnd.objects.create(
            account=account,
            workflow=workflow,
            group_or=group_or,
            field='non-existent-source-field',
            operator=FieldRuleOperator.EQUAL,
            value='yes',
            api_name='group-and-ms',
        )

        # act
        FieldRuleCheckService(ruleset.field, user.timezone).apply_rulesets(
            [ruleset],
            fields_by_api_name=field_map(target_field),
        )

        # assert
        assert target_field.is_hidden is True

    def test_validator_rule__satisfied__passes(self):
        # arrange
        account = create_test_account()
        user = create_test_owner(account=account)
        workflow = create_test_workflow(user=user, tasks_count=1)
        task = workflow.tasks.first()

        field = TaskField.objects.create(
            name='Age Field',
            api_name='age-field',
            type=FieldType.NUMBER,
            value='25',
            workflow=workflow,
            task=task,
            account=account,
        )
        ruleset = FieldRuleSet.objects.create(
            account=account,
            workflow=workflow,
            field=field,
            name='Age must be >= 18',
            type=FieldRuleType.VALIDATOR,
            message='Age must be greater than 17',
            order=1,
            api_name='ruleset-v1',
        )
        group_or = FieldRuleGroupOr.objects.create(
            account=account,
            workflow=workflow,
            ruleset=ruleset,
            api_name='group-or-v1',
        )
        FieldRuleGroupAnd.objects.create(
            account=account,
            workflow=workflow,
            group_or=group_or,
            field=field.api_name,
            operator=FieldRuleOperator.GREATER_THAN,
            value='17',
            api_name='group-and-v1',
        )

        # act & assert: does not raise
        FieldRuleCheckService(ruleset.field, user.timezone).apply_rulesets(
            [ruleset],
            fields_by_api_name=field_map(field),
        )

    def test_validator__non_required_empty__skipped(self):

        """ Non-required field with no value skips validator. """

        # arrange
        account = create_test_account()
        user = create_test_owner(account=account)
        workflow = create_test_workflow(user=user, tasks_count=1)
        task = workflow.tasks.first()

        field = TaskField.objects.create(
            name='Amount',
            api_name='amount-field',
            type=FieldType.NUMBER,
            value='',
            is_required=False,
            workflow=workflow,
            task=task,
            account=account,
        )
        ruleset = FieldRuleSet.objects.create(
            account=account,
            workflow=workflow,
            field=field,
            name='Must be > 0',
            type=FieldRuleType.VALIDATOR,
            message='Value must be greater than 0',
            order=1,
            api_name='ruleset-opt-empty',
        )
        group_or = FieldRuleGroupOr.objects.create(
            account=account,
            workflow=workflow,
            ruleset=ruleset,
            api_name='group-or-opt-empty',
        )
        FieldRuleGroupAnd.objects.create(
            account=account,
            workflow=workflow,
            group_or=group_or,
            field=field.api_name,
            operator=FieldRuleOperator.GREATER_THAN,
            value='0',
            api_name='group-and-opt-empty',
        )

        # act & assert: does not raise
        FieldRuleCheckService(
            ruleset.field, user.timezone,
        ).apply_rulesets(
            [ruleset],
            fields_by_api_name=field_map(field),
        )

    def test_validator__non_required_filled__validated(self):

        """ Non-required field with a value is still validated. """

        # arrange
        account = create_test_account()
        user = create_test_owner(account=account)
        workflow = create_test_workflow(user=user, tasks_count=1)
        task = workflow.tasks.first()

        field = TaskField.objects.create(
            name='Amount',
            api_name='amount-field',
            type=FieldType.NUMBER,
            value='-5',
            is_required=False,
            workflow=workflow,
            task=task,
            account=account,
        )
        ruleset = FieldRuleSet.objects.create(
            account=account,
            workflow=workflow,
            field=field,
            name='Must be > 0',
            type=FieldRuleType.VALIDATOR,
            message='Value must be greater than 0',
            order=1,
            api_name='ruleset-opt-filled',
        )
        group_or = FieldRuleGroupOr.objects.create(
            account=account,
            workflow=workflow,
            ruleset=ruleset,
            api_name='group-or-opt-filled',
        )
        FieldRuleGroupAnd.objects.create(
            account=account,
            workflow=workflow,
            group_or=group_or,
            field=field.api_name,
            operator=FieldRuleOperator.GREATER_THAN,
            value='0',
            api_name='group-and-opt-filled',
        )

        # act & assert
        with pytest.raises(FieldRuleCheckServiceException) as exc_info:
            FieldRuleCheckService(
                ruleset.field, user.timezone,
            ).apply_rulesets(
                [ruleset],
                fields_by_api_name=field_map(field),
            )

        assert exc_info.value.field_api_name == 'amount-field'
        assert exc_info.value.message == (
            'Value must be greater than 0'
        )

    def test_validator__non_required_user_with_id__validated(self):

        """Non-required User field with empty value but filled
        user_id is treated as filled → validator must run."""

        # arrange
        account = create_test_account()
        user = create_test_owner(account=account)
        workflow = create_test_workflow(
            user=user, tasks_count=1,
        )
        task = workflow.tasks.first()
        trigger = TaskField.objects.create(
            name='Trigger',
            api_name='trigger-1',
            type=FieldType.STRING,
            value='blocked',
            workflow=workflow,
            task=task,
            account=account,
        )
        user_field = TaskField.objects.create(
            name='Assignee',
            api_name='assignee-1',
            type=FieldType.USER,
            value='',
            user_id=user.id,
            is_required=False,
            workflow=workflow,
            task=task,
            account=account,
        )
        ruleset = FieldRuleSet.objects.create(
            account=account,
            workflow=workflow,
            field=user_field,
            name='Must not be blocked',
            type=FieldRuleType.VALIDATOR,
            message='Blocked user',
            order=1,
            api_name='rs-val-user-1',
        )
        group_or = FieldRuleGroupOr.objects.create(
            account=account,
            workflow=workflow,
            ruleset=ruleset,
            api_name='gor-val-user-1',
        )
        FieldRuleGroupAnd.objects.create(
            account=account,
            workflow=workflow,
            group_or=group_or,
            field=trigger.api_name,
            operator=FieldRuleOperator.NOT_EQUAL,
            value='blocked',
            api_name='gand-val-user-1',
        )

        # act & assert — validator runs, condition fails → raise
        with pytest.raises(
            FieldRuleCheckServiceException,
        ) as exc_info:
            FieldRuleCheckService(
                ruleset.field, user.timezone,
            ).apply_rulesets(
                [ruleset],
                fields_by_api_name=field_map(
                    trigger, user_field,
                ),
            )

        assert exc_info.value.field_api_name == 'assignee-1'

    def test_validator__non_required_user_with_group_id__validated(
        self,
    ):

        """Non-required User field with empty value but filled
        group_id is treated as filled → validator must run."""

        # arrange
        account = create_test_account()
        user = create_test_owner(account=account)
        workflow = create_test_workflow(
            user=user, tasks_count=1,
        )
        task = workflow.tasks.first()
        trigger = TaskField.objects.create(
            name='Trigger',
            api_name='trigger-2',
            type=FieldType.STRING,
            value='blocked',
            workflow=workflow,
            task=task,
            account=account,
        )
        group_field = TaskField.objects.create(
            name='Team',
            api_name='team-1',
            type=FieldType.USER,
            value='',
            group_id=999,
            is_required=False,
            workflow=workflow,
            task=task,
            account=account,
        )
        ruleset = FieldRuleSet.objects.create(
            account=account,
            workflow=workflow,
            field=group_field,
            name='Must not be blocked',
            type=FieldRuleType.VALIDATOR,
            message='Blocked group',
            order=1,
            api_name='rs-val-grp-1',
        )
        group_or = FieldRuleGroupOr.objects.create(
            account=account,
            workflow=workflow,
            ruleset=ruleset,
            api_name='gor-val-grp-1',
        )
        FieldRuleGroupAnd.objects.create(
            account=account,
            workflow=workflow,
            group_or=group_or,
            field=trigger.api_name,
            operator=FieldRuleOperator.NOT_EQUAL,
            value='blocked',
            api_name='gand-val-grp-1',
        )

        # act & assert — validator runs, condition fails → raise
        with pytest.raises(
            FieldRuleCheckServiceException,
        ) as exc_info:
            FieldRuleCheckService(
                ruleset.field, user.timezone,
            ).apply_rulesets(
                [ruleset],
                fields_by_api_name=field_map(
                    trigger, group_field,
                ),
            )

        assert exc_info.value.field_api_name == 'team-1'

    def test_validator_rule__empty_groups_and__passes(self):

        """ An OR group with no AND predicates satisfies the validator. """

        # arrange
        account = create_test_account()
        user = create_test_owner(account=account)
        workflow = create_test_workflow(user=user, tasks_count=1)
        task = workflow.tasks.first()
        field = TaskField.objects.create(
            name='Age Field',
            api_name='age-field',
            type=FieldType.NUMBER,
            value='16',
            workflow=workflow,
            task=task,
            account=account,
        )
        ruleset = FieldRuleSet.objects.create(
            account=account,
            workflow=workflow,
            field=field,
            name='Age validator',
            type=FieldRuleType.VALIDATOR,
            message='Age must be greater than 17',
            order=1,
            api_name='ruleset-empty-and',
        )
        FieldRuleGroupOr.objects.create(
            account=account,
            workflow=workflow,
            ruleset=ruleset,
            api_name='group-or-empty-and',
        )

        # act & assert: does not raise
        FieldRuleCheckService(ruleset.field, user.timezone).apply_rulesets(
            [ruleset],
            fields_by_api_name=field_map(field),
        )

    def test_validator_rule__empty_groups_or__passes(self):

        """ A validator with no OR groups does not raise. """

        # arrange
        account = create_test_account()
        user = create_test_owner(account=account)
        workflow = create_test_workflow(user=user, tasks_count=1)
        task = workflow.tasks.first()
        field = TaskField.objects.create(
            name='Age Field',
            api_name='age-field',
            type=FieldType.NUMBER,
            value='16',
            workflow=workflow,
            task=task,
            account=account,
        )
        ruleset = FieldRuleSet.objects.create(
            account=account,
            workflow=workflow,
            field=field,
            name='Age validator',
            type=FieldRuleType.VALIDATOR,
            message='Age must be greater than 17',
            order=1,
            api_name='ruleset-empty-or',
        )

        # act & assert: does not raise
        FieldRuleCheckService(ruleset.field, user.timezone).apply_rulesets(
            [ruleset],
            fields_by_api_name=field_map(field),
        )

    def test_validator_rule__not_satisfied__raises_exception(self):
        # arrange
        account = create_test_account()
        user = create_test_owner(account=account)
        workflow = create_test_workflow(user=user, tasks_count=1)
        task = workflow.tasks.first()

        field = TaskField.objects.create(
            name='Age Field',
            api_name='age-field',
            type=FieldType.NUMBER,
            value='16',
            workflow=workflow,
            task=task,
            account=account,
        )
        ruleset = FieldRuleSet.objects.create(
            account=account,
            workflow=workflow,
            field=field,
            name='Age must be > 17',
            type=FieldRuleType.VALIDATOR,
            message='Age must be greater than 17',
            order=1,
            api_name='ruleset-v1',
        )
        group_or = FieldRuleGroupOr.objects.create(
            account=account,
            workflow=workflow,
            ruleset=ruleset,
            api_name='group-or-v1',
        )
        FieldRuleGroupAnd.objects.create(
            account=account,
            workflow=workflow,
            group_or=group_or,
            field=field.api_name,
            operator=FieldRuleOperator.GREATER_THAN,
            value='17',
            api_name='group-and-v1',
        )

        # act & assert
        with pytest.raises(FieldRuleCheckServiceException) as exc_info:
            FieldRuleCheckService(ruleset.field, user.timezone).apply_rulesets(
                [ruleset],
                fields_by_api_name=field_map(field),
            )

        assert exc_info.value.field_api_name == 'age-field'
        assert exc_info.value.message == 'Age must be greater than 17'

    def test_validator_rule__not_satisfied_no_message__raises_default_message(
        self,
    ):
        # arrange
        account = create_test_account()
        user = create_test_owner(account=account)
        workflow = create_test_workflow(user=user, tasks_count=1)
        task = workflow.tasks.first()

        field = TaskField.objects.create(
            name='Age Field',
            api_name='age-field',
            type=FieldType.NUMBER,
            value='16',
            workflow=workflow,
            task=task,
            account=account,
        )
        ruleset = FieldRuleSet.objects.create(
            account=account,
            workflow=workflow,
            field=field,
            name='Age must be > 17',
            type=FieldRuleType.VALIDATOR,
            message=None,
            order=1,
            api_name='ruleset-v1',
        )
        group_or = FieldRuleGroupOr.objects.create(
            account=account,
            workflow=workflow,
            ruleset=ruleset,
            api_name='group-or-v1',
        )
        FieldRuleGroupAnd.objects.create(
            account=account,
            workflow=workflow,
            group_or=group_or,
            field=field.api_name,
            operator=FieldRuleOperator.GREATER_THAN,
            value='17',
            api_name='group-and-v1',
        )

        # act & assert
        with pytest.raises(FieldRuleCheckServiceException) as exc_info:
            FieldRuleCheckService(ruleset.field, user.timezone).apply_rulesets(
                [ruleset],
                fields_by_api_name=field_map(field),
            )

        assert exc_info.value.field_api_name == 'age-field'
        assert exc_info.value.message == MSG_PW_0096

    def test_validator_rule__hidden_field__skipped(self):
        # arrange
        account = create_test_account()
        user = create_test_owner(account=account)
        workflow = create_test_workflow(user=user, tasks_count=1)
        task = workflow.tasks.first()

        field = TaskField.objects.create(
            name='Hidden Field',
            api_name='hidden-field',
            type=FieldType.NUMBER,
            value='10',
            workflow=workflow,
            task=task,
            account=account,
            is_hidden=True,
        )
        ruleset = FieldRuleSet.objects.create(
            account=account,
            workflow=workflow,
            field=field,
            name='Validator on hidden',
            type=FieldRuleType.VALIDATOR,
            message='Should not fail because field is hidden',
            order=1,
            api_name='ruleset-hidden',
        )
        group_or = FieldRuleGroupOr.objects.create(
            account=account,
            workflow=workflow,
            ruleset=ruleset,
            api_name='group-or-h',
        )
        FieldRuleGroupAnd.objects.create(
            account=account,
            workflow=workflow,
            group_or=group_or,
            field=field.api_name,
            operator=FieldRuleOperator.GREATER_THAN,
            value='100',
            api_name='group-and-h',
        )

        # act & assert: does not raise because field is hidden
        FieldRuleCheckService(ruleset.field, user.timezone).apply_rulesets(
            [ruleset],
            fields_by_api_name=field_map(field),
        )

    def test_validator_rule__hidden_by_show__skipped(self):

        """ A show rule that hides the field in this call skips its
            validator. """

        # arrange
        account = create_test_account()
        user = create_test_owner(account=account)
        workflow = create_test_workflow(user=user, tasks_count=1)
        task = workflow.tasks.first()
        source_field = TaskField.objects.create(
            name='Source Field',
            api_name='source-field',
            type=FieldType.STRING,
            value='rejected',
            workflow=workflow,
            task=task,
            account=account,
        )
        target_field = TaskField.objects.create(
            name='Target Field',
            api_name='target-field',
            type=FieldType.NUMBER,
            value='10',
            workflow=workflow,
            task=task,
            account=account,
            is_hidden=False,
        )
        show_ruleset = FieldRuleSet.objects.create(
            account=account,
            workflow=workflow,
            field=target_field,
            name='Show target',
            type=FieldRuleType.SHOW,
            order=1,
            api_name='ruleset-show',
        )
        show_group_or = FieldRuleGroupOr.objects.create(
            account=account,
            workflow=workflow,
            ruleset=show_ruleset,
            api_name='group-or-show',
        )
        FieldRuleGroupAnd.objects.create(
            account=account,
            workflow=workflow,
            group_or=show_group_or,
            field=source_field.api_name,
            operator=FieldRuleOperator.EQUAL,
            value='approved',
            api_name='group-and-show',
        )
        validator_ruleset = FieldRuleSet.objects.create(
            account=account,
            workflow=workflow,
            field=target_field,
            name='Target must be > 100',
            type=FieldRuleType.VALIDATOR,
            message='Should not fail because show hid the field',
            order=2,
            api_name='ruleset-validator',
        )
        validator_group_or = FieldRuleGroupOr.objects.create(
            account=account,
            workflow=workflow,
            ruleset=validator_ruleset,
            api_name='group-or-validator',
        )
        FieldRuleGroupAnd.objects.create(
            account=account,
            workflow=workflow,
            group_or=validator_group_or,
            field=target_field.api_name,
            operator=FieldRuleOperator.GREATER_THAN,
            value='100',
            api_name='group-and-validator',
        )

        # act
        service = FieldRuleCheckService(
            show_ruleset.field, user.timezone,
        )
        service.apply_rulesets(
            [show_ruleset, validator_ruleset],
            fields_by_api_name=field_map(source_field, target_field),
        )

        # assert
        assert target_field.is_hidden is True

    def test_show_rule__same_local_day__field_is_visible(self):

        """ Date rule compares the calendar day in the user timezone. """

        # arrange
        account = create_test_account()
        user = create_test_owner(
            account=account,
            tz='America/Los_Angeles',
        )
        workflow = create_test_workflow(user=user, tasks_count=1)
        task = workflow.tasks.first()
        utc_early = datetime(2026, 1, 15, 7, 30, tzinfo=dt_timezone.utc)
        utc_noon = datetime(2026, 1, 14, 20, 0, tzinfo=dt_timezone.utc)
        date_field = TaskField.objects.create(
            name='Date Field',
            api_name='date-field',
            type=FieldType.DATE,
            value=str(int(utc_early.timestamp())),
            workflow=workflow,
            task=task,
            account=account,
        )
        target_field = TaskField.objects.create(
            name='Target Field',
            api_name='target-field',
            type=FieldType.STRING,
            workflow=workflow,
            task=task,
            account=account,
            is_hidden=True,
        )
        ruleset = FieldRuleSet.objects.create(
            account=account,
            workflow=workflow,
            field=target_field,
            name='Show on local day',
            type=FieldRuleType.SHOW,
            order=1,
            api_name='ruleset-date',
        )
        group_or = FieldRuleGroupOr.objects.create(
            account=account,
            workflow=workflow,
            ruleset=ruleset,
            api_name='group-or-date',
        )
        FieldRuleGroupAnd.objects.create(
            account=account,
            workflow=workflow,
            group_or=group_or,
            field=date_field.api_name,
            operator=FieldRuleOperator.EQUAL,
            value=str(int(utc_noon.timestamp())),
            api_name='group-and-date',
        )

        # act
        FieldRuleCheckService(ruleset.field, user.timezone).apply_rulesets(
            [ruleset],
            fields_by_api_name=field_map(date_field, target_field),
        )

        # assert
        assert target_field.is_hidden is False

    def test_show_rule__bad_date__field_stays_hidden(self):

        """ A stored value that is not a timestamp fails the predicate. """

        # arrange
        account = create_test_account()
        user = create_test_owner(account=account)
        workflow = create_test_workflow(user=user, tasks_count=1)
        task = workflow.tasks.first()
        date_field = TaskField.objects.create(
            name='Date Field',
            api_name='date-field',
            type=FieldType.DATE,
            value='1e20',
            workflow=workflow,
            task=task,
            account=account,
        )
        target_field = TaskField.objects.create(
            name='Target Field',
            api_name='target-field',
            type=FieldType.STRING,
            workflow=workflow,
            task=task,
            account=account,
            is_hidden=True,
        )
        ruleset = FieldRuleSet.objects.create(
            account=account,
            workflow=workflow,
            field=target_field,
            name='Show on date',
            type=FieldRuleType.SHOW,
            order=1,
            api_name='ruleset-bad-date',
        )
        group_or = FieldRuleGroupOr.objects.create(
            account=account,
            workflow=workflow,
            ruleset=ruleset,
            api_name='group-or-bad-date',
        )
        FieldRuleGroupAnd.objects.create(
            account=account,
            workflow=workflow,
            group_or=group_or,
            field=date_field.api_name,
            operator=FieldRuleOperator.EQUAL,
            value='1700000000',
            api_name='group-and-bad-date',
        )

        # act
        FieldRuleCheckService(ruleset.field, user.timezone).apply_rulesets(
            [ruleset],
            fields_by_api_name=field_map(date_field, target_field),
        )

        # assert
        assert target_field.is_hidden is True

    def test_number_value__blank_and_invalid__none(self):

        """ A stored value that is not a decimal fails the predicate. """

        # arrange
        account = create_test_account()
        user = create_test_owner(account=account)
        workflow = create_test_workflow(user=user, tasks_count=1)
        task = workflow.tasks.first()
        field = TaskField.objects.create(
            name='Age',
            api_name='age-field',
            type=FieldType.NUMBER,
            value='',
            workflow=workflow,
            task=task,
            account=account,
        )
        service = FieldRuleCheckService(field, user.timezone)

        # act
        blank = service._get_number_value(
            field,
            FieldRuleOperator.EQUAL,
            '',
        )
        field.value = 'nope'
        invalid = service._get_number_value(
            field,
            FieldRuleOperator.EQUAL,
            '12x',
        )

        # assert
        assert blank == (None, None)
        assert invalid == (None, None)

    def test_prepare_values__unknown_type__raw_comparison(self):

        """ A type outside the map keeps the raw comparison. """

        # arrange
        account = create_test_account()
        user = create_test_owner(account=account)
        workflow = create_test_workflow(user=user, tasks_count=1)
        task = workflow.tasks.first()
        field = TaskField.objects.create(
            name='Custom',
            api_name='custom-field',
            type=FieldType.STRING,
            value='raw',
            workflow=workflow,
            task=task,
            account=account,
        )
        field.type = 'custom'
        service = FieldRuleCheckService(field, user.timezone)

        # act
        values = service._prepare_values(
            source=field,
            operator=FieldRuleOperator.EQUAL,
            raw_value='',
        )

        # assert
        assert values == ('raw', '')

    def test_show_rule__file_exists__field_is_visible(self):

        """ File with attachments passes EXIST rule. """

        # arrange
        account = create_test_account()
        user = create_test_owner(account=account)
        workflow = create_test_workflow(user=user, tasks_count=1)
        task = workflow.tasks.first()

        source_field = TaskField.objects.create(
            name='File Source',
            api_name='file-source',
            type=FieldType.FILE,
            value='',
            workflow=workflow,
            task=task,
            account=account,
        )
        Attachment.objects.create(
            file_id='doc.pdf',
            account=account,
            source_type=SourceType.TASK,
            access_type=AccessType.RESTRICTED,
            output=source_field,
            workflow=workflow,
        )
        target_field = TaskField.objects.create(
            name='Target Field',
            api_name='target-field',
            type=FieldType.STRING,
            workflow=workflow,
            task=task,
            account=account,
            is_hidden=True,
        )
        ruleset = FieldRuleSet.objects.create(
            account=account,
            workflow=workflow,
            field=target_field,
            name='Show when file exists',
            type=FieldRuleType.SHOW,
            order=1,
            api_name='ruleset-file-ex',
        )
        group_or = FieldRuleGroupOr.objects.create(
            account=account,
            workflow=workflow,
            ruleset=ruleset,
            api_name='group-or-file-ex',
        )
        FieldRuleGroupAnd.objects.create(
            account=account,
            workflow=workflow,
            group_or=group_or,
            field=source_field.api_name,
            operator=FieldRuleOperator.EXIST,
            api_name='group-and-file-ex',
        )

        # act
        FieldRuleCheckService(
            ruleset.field, user.timezone,
        ).apply_rulesets(
            [ruleset],
            fields_by_api_name=field_map(
                source_field, target_field,
            ),
        )

        # assert
        assert target_field.is_hidden is False

    def test_show_rule__file_not_exists__field_is_visible(self):

        """ File without attachments passes NOT_EXIST rule. """

        # arrange
        account = create_test_account()
        user = create_test_owner(account=account)
        workflow = create_test_workflow(user=user, tasks_count=1)
        task = workflow.tasks.first()

        source_field = TaskField.objects.create(
            name='File Source',
            api_name='file-source',
            type=FieldType.FILE,
            value='',
            workflow=workflow,
            task=task,
            account=account,
        )
        target_field = TaskField.objects.create(
            name='Target Field',
            api_name='target-field',
            type=FieldType.STRING,
            workflow=workflow,
            task=task,
            account=account,
            is_hidden=True,
        )
        ruleset = FieldRuleSet.objects.create(
            account=account,
            workflow=workflow,
            field=target_field,
            name='Show when file not exists',
            type=FieldRuleType.SHOW,
            order=1,
            api_name='ruleset-file-nex',
        )
        group_or = FieldRuleGroupOr.objects.create(
            account=account,
            workflow=workflow,
            ruleset=ruleset,
            api_name='group-or-file-nex',
        )
        FieldRuleGroupAnd.objects.create(
            account=account,
            workflow=workflow,
            group_or=group_or,
            field=source_field.api_name,
            operator=FieldRuleOperator.NOT_EXIST,
            api_name='group-and-file-nex',
        )

        # act
        FieldRuleCheckService(
            ruleset.field, user.timezone,
        ).apply_rulesets(
            [ruleset],
            fields_by_api_name=field_map(
                source_field, target_field,
            ),
        )

        # assert
        assert target_field.is_hidden is False

    def test_show_rule__unknown_operator__field_is_hidden(self):

        """ Unknown operator falls back to None → hidden. """

        # arrange
        account = create_test_account()
        user = create_test_owner(account=account)
        workflow = create_test_workflow(user=user, tasks_count=1)
        task = workflow.tasks.first()

        source_field = TaskField.objects.create(
            name='Source Field',
            api_name='source-field',
            type=FieldType.STRING,
            value='yes',
            workflow=workflow,
            task=task,
            account=account,
        )
        target_field = TaskField.objects.create(
            name='Target Field',
            api_name='target-field',
            type=FieldType.STRING,
            workflow=workflow,
            task=task,
            account=account,
            is_hidden=True,
        )
        ruleset = FieldRuleSet.objects.create(
            account=account,
            workflow=workflow,
            field=target_field,
            name='Show unknown op',
            type=FieldRuleType.SHOW,
            order=1,
            api_name='ruleset-unk-op',
        )
        group_or = FieldRuleGroupOr.objects.create(
            account=account,
            workflow=workflow,
            ruleset=ruleset,
            api_name='group-or-unk-op',
        )
        FieldRuleGroupAnd.objects.create(
            account=account,
            workflow=workflow,
            group_or=group_or,
            field=source_field.api_name,
            operator='nonexistent_op',
            api_name='group-and-unk-op',
        )

        # act
        FieldRuleCheckService(
            ruleset.field, user.timezone,
        ).apply_rulesets(
            [ruleset],
            fields_by_api_name=field_map(
                source_field, target_field,
            ),
        )

        # assert
        assert target_field.is_hidden is True

    def test_show_rule__checkbox_empty__contains_false__hidden(
        self,
    ):

        """ Empty checkbox → set() → CONTAIN fails. """

        # arrange
        account = create_test_account()
        user = create_test_owner(account=account)
        workflow = create_test_workflow(user=user, tasks_count=1)
        task = workflow.tasks.first()

        source_field = TaskField.objects.create(
            name='Checkbox Source',
            api_name='checkbox-source',
            type=FieldType.CHECKBOX,
            value='',
            workflow=workflow,
            task=task,
            account=account,
        )
        target_field = TaskField.objects.create(
            name='Target Field',
            api_name='target-field',
            type=FieldType.STRING,
            workflow=workflow,
            task=task,
            account=account,
            is_hidden=True,
        )
        ruleset = FieldRuleSet.objects.create(
            account=account,
            workflow=workflow,
            field=target_field,
            name='Show when contains option-a',
            type=FieldRuleType.SHOW,
            order=1,
            api_name='ruleset-chk-empty',
        )
        group_or = FieldRuleGroupOr.objects.create(
            account=account,
            workflow=workflow,
            ruleset=ruleset,
            api_name='group-or-chk-empty',
        )
        FieldRuleGroupAnd.objects.create(
            account=account,
            workflow=workflow,
            group_or=group_or,
            field=source_field.api_name,
            operator=FieldRuleOperator.CONTAIN,
            value='option-a',
            api_name='group-and-chk-empty',
        )

        # act
        FieldRuleCheckService(
            ruleset.field, user.timezone,
        ).apply_rulesets(
            [ruleset],
            fields_by_api_name=field_map(
                source_field, target_field,
            ),
        )

        # assert
        assert target_field.is_hidden is True

    def test_show_rule__user_exist_no_value_type__group_id(
        self,
    ):

        """ EXIST + no value_type → user_id or group_id. """

        # arrange
        account = create_test_account()
        user = create_test_owner(account=account)
        workflow = create_test_workflow(user=user, tasks_count=1)
        task = workflow.tasks.first()

        source_field = TaskField.objects.create(
            name='User Source',
            api_name='user-source',
            type=FieldType.USER,
            user_id=None,
            group_id=42,
            workflow=workflow,
            task=task,
            account=account,
        )
        target_field = TaskField.objects.create(
            name='Target Field',
            api_name='target-field',
            type=FieldType.STRING,
            workflow=workflow,
            task=task,
            account=account,
            is_hidden=True,
        )
        ruleset = FieldRuleSet.objects.create(
            account=account,
            workflow=workflow,
            field=target_field,
            name='Show when user exists',
            type=FieldRuleType.SHOW,
            order=1,
            api_name='ruleset-usr-exist',
        )
        group_or = FieldRuleGroupOr.objects.create(
            account=account,
            workflow=workflow,
            ruleset=ruleset,
            api_name='group-or-usr-exist',
        )
        FieldRuleGroupAnd.objects.create(
            account=account,
            workflow=workflow,
            group_or=group_or,
            field=source_field.api_name,
            operator=FieldRuleOperator.EXIST,
            api_name='group-and-usr-exist',
        )

        # act
        FieldRuleCheckService(
            ruleset.field, user.timezone,
        ).apply_rulesets(
            [ruleset],
            fields_by_api_name=field_map(
                source_field, target_field,
            ),
        )

        # assert
        assert target_field.is_hidden is False

    def test_validator_rule__self_ref__field_none__uses_self(
        self,
    ):

        """ field=None in predicate → self-reference. """

        # arrange
        account = create_test_account()
        user = create_test_owner(account=account)
        workflow = create_test_workflow(user=user, tasks_count=1)
        task = workflow.tasks.first()

        field = TaskField.objects.create(
            name='Number Field',
            api_name='number-field',
            type=FieldType.NUMBER,
            value='5',
            workflow=workflow,
            task=task,
            account=account,
        )
        ruleset = FieldRuleSet.objects.create(
            account=account,
            workflow=workflow,
            field=field,
            name='Must be > 10',
            type=FieldRuleType.VALIDATOR,
            message='Must be > 10',
            order=1,
            api_name='ruleset-self-ref',
        )
        group_or = FieldRuleGroupOr.objects.create(
            account=account,
            workflow=workflow,
            ruleset=ruleset,
            api_name='group-or-self-ref',
        )
        FieldRuleGroupAnd.objects.create(
            account=account,
            workflow=workflow,
            group_or=group_or,
            field=None,
            operator=FieldRuleOperator.GREATER_THAN,
            value='10',
            api_name='group-and-self-ref',
        )

        # act & assert
        with pytest.raises(
            FieldRuleCheckServiceException,
        ) as exc_info:
            FieldRuleCheckService(
                ruleset.field, user.timezone,
            ).apply_rulesets(
                [ruleset],
                fields_by_api_name=field_map(field),
            )

        assert exc_info.value.field_api_name == 'number-field'
        assert exc_info.value.message == 'Must be > 10'

    def test_show_rule__string_exists__field_is_visible(self):

        """ STRING + EXIST → value truthy → visible. """

        # arrange
        account = create_test_account()
        user = create_test_owner(account=account)
        workflow = create_test_workflow(user=user, tasks_count=1)
        task = workflow.tasks.first()

        source_field = TaskField.objects.create(
            name='Source Field',
            api_name='source-field',
            type=FieldType.STRING,
            value='hello',
            workflow=workflow,
            task=task,
            account=account,
        )
        target_field = TaskField.objects.create(
            name='Target Field',
            api_name='target-field',
            type=FieldType.STRING,
            workflow=workflow,
            task=task,
            account=account,
            is_hidden=True,
        )
        ruleset = FieldRuleSet.objects.create(
            account=account,
            workflow=workflow,
            field=target_field,
            name='Show when string exists',
            type=FieldRuleType.SHOW,
            order=1,
            api_name='ruleset-str-exist',
        )
        group_or = FieldRuleGroupOr.objects.create(
            account=account,
            workflow=workflow,
            ruleset=ruleset,
            api_name='group-or-str-exist',
        )
        FieldRuleGroupAnd.objects.create(
            account=account,
            workflow=workflow,
            group_or=group_or,
            field=source_field.api_name,
            operator=FieldRuleOperator.EXIST,
            api_name='group-and-str-exist',
        )

        # act
        FieldRuleCheckService(
            ruleset.field, user.timezone,
        ).apply_rulesets(
            [ruleset],
            fields_by_api_name=field_map(
                source_field, target_field,
            ),
        )

        # assert
        assert target_field.is_hidden is False

    def test_show_rule__radio_equal__field_is_visible(self):

        """ RADIO + EQUAL → matching value → visible. """

        # arrange
        account = create_test_account()
        user = create_test_owner(account=account)
        workflow = create_test_workflow(user=user, tasks_count=1)
        task = workflow.tasks.first()

        source_field = TaskField.objects.create(
            name='Radio Source',
            api_name='radio-source',
            type=FieldType.RADIO,
            value='option-b',
            workflow=workflow,
            task=task,
            account=account,
        )
        target_field = TaskField.objects.create(
            name='Target Field',
            api_name='target-field',
            type=FieldType.STRING,
            workflow=workflow,
            task=task,
            account=account,
            is_hidden=True,
        )
        ruleset = FieldRuleSet.objects.create(
            account=account,
            workflow=workflow,
            field=target_field,
            name='Show when radio is option-b',
            type=FieldRuleType.SHOW,
            order=1,
            api_name='ruleset-radio-eq',
        )
        group_or = FieldRuleGroupOr.objects.create(
            account=account,
            workflow=workflow,
            ruleset=ruleset,
            api_name='group-or-radio-eq',
        )
        FieldRuleGroupAnd.objects.create(
            account=account,
            workflow=workflow,
            group_or=group_or,
            field=source_field.api_name,
            operator=FieldRuleOperator.EQUAL,
            value='option-b',
            api_name='group-and-radio-eq',
        )

        # act
        FieldRuleCheckService(
            ruleset.field, user.timezone,
        ).apply_rulesets(
            [ruleset],
            fields_by_api_name=field_map(
                source_field, target_field,
            ),
        )

        # assert
        assert target_field.is_hidden is False


class TestFieldRuleActionIntegration:

    def test_complete_task__validator_failed__raises_exception(
        self,
        mocker,
    ):
        # arrange
        account = create_test_account()
        user = create_test_owner(account=account)
        workflow = create_test_workflow(user=user, tasks_count=1)
        task = workflow.tasks.first()

        mocker.patch(
            'src.processes.services.workflow_action.WorkflowEventService'
            '.task_complete_event',
        )
        mocker.patch(
            'src.processes.services.workflow_action.AnalyticService'
            '.task_completed',
        )
        mocker.patch(
            'src.processes.services.workflow_action'
            '.send_task_completed_websocket.delay',
        )

        field = TaskField.objects.create(
            name='Score',
            api_name='score-field',
            type=FieldType.NUMBER,
            value='5',
            workflow=workflow,
            task=task,
            account=account,
        )
        ruleset = FieldRuleSet.objects.create(
            account=account,
            workflow=workflow,
            field=field,
            name='Score validator',
            type=FieldRuleType.VALIDATOR,
            message='Score must be greater than 10',
            order=1,
            api_name='ruleset-score',
        )
        group_or = FieldRuleGroupOr.objects.create(
            account=account,
            workflow=workflow,
            ruleset=ruleset,
            api_name='group-or-s',
        )
        FieldRuleGroupAnd.objects.create(
            account=account,
            workflow=workflow,
            group_or=group_or,
            field=field.api_name,
            operator=FieldRuleOperator.GREATER_THAN,
            value='10',
            api_name='group-and-s',
        )

        service = WorkflowActionService(
            workflow=workflow,
            user=user,
        )

        # act & assert
        with pytest.raises(FieldRuleCheckServiceException) as exc_info:
            service.complete_task_for_user(
                task=task,
                fields_values={'score-field': '8'},
            )

        assert exc_info.value.field_api_name == 'score-field'
        assert exc_info.value.message == 'Score must be greater than 10'

    def test_complete_task__validator_passed_and_show_rules_applied(
        self,
        mocker,
    ):
        # arrange
        account = create_test_account()
        user = create_test_owner(account=account)
        workflow = create_test_workflow(user=user, tasks_count=2)
        task_1 = workflow.tasks.get(number=1)

        mocker.patch(
            'src.processes.services.workflow_action.WorkflowEventService'
            '.task_complete_event',
        )
        mocker.patch(
            'src.processes.services.workflow_action.AnalyticService'
            '.task_completed',
        )
        mocker.patch(
            'src.processes.services.workflow_action'
            '.send_task_completed_websocket.delay',
        )

        field_1 = TaskField.objects.create(
            name='Choice',
            api_name='choice-field',
            type=FieldType.STRING,
            value='',
            workflow=workflow,
            task=task_1,
            account=account,
        )
        field_2 = TaskField.objects.create(
            name='Dependent Field',
            api_name='dep-field',
            type=FieldType.STRING,
            workflow=workflow,
            task=task_1,
            account=account,
            is_hidden=True,
        )
        ruleset = FieldRuleSet.objects.create(
            account=account,
            workflow=workflow,
            field=field_2,
            name='Show dependent when Choice is yes',
            type=FieldRuleType.SHOW,
            order=1,
            api_name='ruleset-show-dep',
        )
        group_or = FieldRuleGroupOr.objects.create(
            account=account,
            workflow=workflow,
            ruleset=ruleset,
            api_name='group-or-dep',
        )
        FieldRuleGroupAnd.objects.create(
            account=account,
            workflow=workflow,
            group_or=group_or,
            field=field_1.api_name,
            operator=FieldRuleOperator.EQUAL,
            value='yes',
            api_name='group-and-dep',
        )

        service = WorkflowActionService(
            workflow=workflow,
            user=user,
        )

        # act
        service.complete_task_for_user(
            task=task_1,
            fields_values={'choice-field': 'yes'},
        )

        # assert
        field_2.refresh_from_db()
        assert field_2.is_hidden is False

    def test_complete_task__show_rules_applied_to_subsequent_tasks(
        self,
        mocker,
    ):
        # arrange
        account = create_test_account()
        user = create_test_owner(account=account)
        workflow = create_test_workflow(user=user, tasks_count=2)
        task_1 = workflow.tasks.get(number=1)
        task_2 = workflow.tasks.get(number=2)

        mocker.patch(
            'src.processes.services.workflow_action.WorkflowEventService'
            '.task_complete_event',
        )
        mocker.patch(
            'src.processes.services.workflow_action.AnalyticService'
            '.task_completed',
        )
        mocker.patch(
            'src.processes.services.workflow_action'
            '.send_task_completed_websocket.delay',
        )

        field_1 = TaskField.objects.create(
            name='Choice on Task 1',
            api_name='choice-field-1',
            type=FieldType.STRING,
            value='',
            workflow=workflow,
            task=task_1,
            account=account,
        )
        field_2 = TaskField.objects.create(
            name='Dependent on Task 2',
            api_name='dep-field-2',
            type=FieldType.STRING,
            workflow=workflow,
            task=task_2,
            account=account,
            is_hidden=True,
        )
        ruleset = FieldRuleSet.objects.create(
            account=account,
            workflow=workflow,
            field=field_2,
            name='Show task 2 field when task 1 choice is yes',
            type=FieldRuleType.SHOW,
            order=1,
            api_name='ruleset-show-task2-dep',
        )
        group_or = FieldRuleGroupOr.objects.create(
            account=account,
            workflow=workflow,
            ruleset=ruleset,
            api_name='group-or-task2-dep',
        )
        FieldRuleGroupAnd.objects.create(
            account=account,
            workflow=workflow,
            group_or=group_or,
            field=field_1.api_name,
            operator=FieldRuleOperator.EQUAL,
            value='yes',
            api_name='group-and-task2-dep',
        )

        service = WorkflowActionService(
            workflow=workflow,
            user=user,
        )

        # act
        service.complete_task_for_user(
            task=task_1,
            fields_values={'choice-field-1': 'yes'},
        )

        # assert
        field_2.refresh_from_db()
        assert field_2.is_hidden is False

    def test_show_rule__checkbox_comma_space__contain_second_option(self):
        # arrange
        account = create_test_account()
        user = create_test_owner(account=account)
        workflow = create_test_workflow(user=user, tasks_count=1)
        task = workflow.tasks.first()

        source_field = TaskField.objects.create(
            name='Checkbox Source',
            api_name='checkbox-source',
            type=FieldType.CHECKBOX,
            value='first option, second option',
            workflow=workflow,
            task=task,
            account=account,
        )
        target_field = TaskField.objects.create(
            name='Target Field',
            api_name='target-field',
            type=FieldType.STRING,
            workflow=workflow,
            task=task,
            account=account,
            is_hidden=True,
        )
        ruleset = FieldRuleSet.objects.create(
            account=account,
            workflow=workflow,
            field=target_field,
            name='Show when contains second option',
            type=FieldRuleType.SHOW,
            order=1,
            api_name='ruleset-chk-contain',
        )
        group_or = FieldRuleGroupOr.objects.create(
            account=account,
            workflow=workflow,
            ruleset=ruleset,
            api_name='group-or-chk',
        )
        FieldRuleGroupAnd.objects.create(
            account=account,
            workflow=workflow,
            group_or=group_or,
            field=source_field.api_name,
            operator=FieldRuleOperator.CONTAIN,
            value='second option',
            api_name='group-and-chk',
        )

        # act
        FieldRuleCheckService(ruleset.field, user.timezone).apply_rulesets(
            [ruleset],
            fields_by_api_name=field_map(source_field, target_field),
        )

        # assert
        assert target_field.is_hidden is False

    def test_show_rule__checkbox_comma_space__equal_all_options(self):
        # arrange
        account = create_test_account()
        user = create_test_owner(account=account)
        workflow = create_test_workflow(user=user, tasks_count=1)
        task = workflow.tasks.first()

        source_field = TaskField.objects.create(
            name='Checkbox Source',
            api_name='checkbox-source',
            type=FieldType.CHECKBOX,
            value='first option, second option',
            workflow=workflow,
            task=task,
            account=account,
        )
        target_field = TaskField.objects.create(
            name='Target Field',
            api_name='target-field',
            type=FieldType.STRING,
            workflow=workflow,
            task=task,
            account=account,
            is_hidden=True,
        )
        ruleset = FieldRuleSet.objects.create(
            account=account,
            workflow=workflow,
            field=target_field,
            name='Show when equals all options',
            type=FieldRuleType.SHOW,
            order=1,
            api_name='ruleset-chk-equal',
        )
        group_or = FieldRuleGroupOr.objects.create(
            account=account,
            workflow=workflow,
            ruleset=ruleset,
            api_name='group-or-chk-eq',
        )
        FieldRuleGroupAnd.objects.create(
            account=account,
            workflow=workflow,
            group_or=group_or,
            field=source_field.api_name,
            operator=FieldRuleOperator.EQUAL,
            value='second option, first option',
            api_name='group-and-chk-eq',
        )

        # act
        FieldRuleCheckService(ruleset.field, user.timezone).apply_rulesets(
            [ruleset],
            fields_by_api_name=field_map(source_field, target_field),
        )

        # assert
        assert target_field.is_hidden is False

    def test_show_rule__user_field_with_group_id__equal(self):

        """ Empty value_type compares user_id and skips group_id. """

        # arrange
        account = create_test_account()
        user = create_test_owner(account=account)
        workflow = create_test_workflow(user=user, tasks_count=1)
        task = workflow.tasks.first()

        source_field = TaskField.objects.create(
            name='User Source',
            api_name='user-source',
            type=FieldType.USER,
            group_id=42,
            user_id=None,
            workflow=workflow,
            task=task,
            account=account,
        )
        target_field = TaskField.objects.create(
            name='Target Field',
            api_name='target-field',
            type=FieldType.STRING,
            workflow=workflow,
            task=task,
            account=account,
            is_hidden=True,
        )
        ruleset = FieldRuleSet.objects.create(
            account=account,
            workflow=workflow,
            field=target_field,
            name='Show when user is 42',
            type=FieldRuleType.SHOW,
            order=1,
            api_name='ruleset-usr-grp',
        )
        group_or = FieldRuleGroupOr.objects.create(
            account=account,
            workflow=workflow,
            ruleset=ruleset,
            api_name='group-or-usr',
        )
        FieldRuleGroupAnd.objects.create(
            account=account,
            workflow=workflow,
            group_or=group_or,
            field=source_field.api_name,
            operator=FieldRuleOperator.EQUAL,
            value='42',
            api_name='group-and-usr',
        )

        # act
        FieldRuleCheckService(ruleset.field, user.timezone).apply_rulesets(
            [ruleset],
            fields_by_api_name=field_map(source_field, target_field),
        )

        # assert
        assert target_field.is_hidden is True

    def test_show_rule__user_field_with_group_id__not_equal(self):
        # arrange
        account = create_test_account()
        user = create_test_owner(account=account)
        workflow = create_test_workflow(user=user, tasks_count=1)
        task = workflow.tasks.first()

        source_field = TaskField.objects.create(
            name='User Source',
            api_name='user-source',
            type=FieldType.USER,
            group_id=42,
            user_id=None,
            workflow=workflow,
            task=task,
            account=account,
        )
        target_field = TaskField.objects.create(
            name='Target Field',
            api_name='target-field',
            type=FieldType.STRING,
            workflow=workflow,
            task=task,
            account=account,
            is_hidden=True,
        )
        ruleset = FieldRuleSet.objects.create(
            account=account,
            workflow=workflow,
            field=target_field,
            name='Show when group is not 99',
            type=FieldRuleType.SHOW,
            order=1,
            api_name='ruleset-usr-grp-neq',
        )
        group_or = FieldRuleGroupOr.objects.create(
            account=account,
            workflow=workflow,
            ruleset=ruleset,
            api_name='group-or-usr-neq',
        )
        FieldRuleGroupAnd.objects.create(
            account=account,
            workflow=workflow,
            group_or=group_or,
            field=source_field.api_name,
            operator=FieldRuleOperator.NOT_EQUAL,
            value='99',
            value_type=FieldRuleValueType.GROUP,
            api_name='group-and-usr-neq',
        )

        # act
        FieldRuleCheckService(ruleset.field, user.timezone).apply_rulesets(
            [ruleset],
            fields_by_api_name=field_map(source_field, target_field),
        )

        # assert
        assert target_field.is_hidden is False

    def test_show_rule__user_type__group_id_stays_hidden(self):

        """ value_type=user does not match the same group id. """

        # arrange
        account = create_test_account()
        user = create_test_owner(account=account)
        workflow = create_test_workflow(user=user, tasks_count=1)
        task = workflow.tasks.first()
        source_field = TaskField.objects.create(
            name='User Source',
            api_name='user-source',
            type=FieldType.USER,
            group_id=42,
            user_id=None,
            workflow=workflow,
            task=task,
            account=account,
        )
        target_field = TaskField.objects.create(
            name='Target Field',
            api_name='target-field',
            type=FieldType.STRING,
            workflow=workflow,
            task=task,
            account=account,
            is_hidden=True,
        )
        ruleset = FieldRuleSet.objects.create(
            account=account,
            workflow=workflow,
            field=target_field,
            name='Show when user is 42',
            type=FieldRuleType.SHOW,
            order=1,
            api_name='ruleset-usr-only',
        )
        group_or = FieldRuleGroupOr.objects.create(
            account=account,
            workflow=workflow,
            ruleset=ruleset,
            api_name='group-or-usr-only',
        )
        FieldRuleGroupAnd.objects.create(
            account=account,
            workflow=workflow,
            group_or=group_or,
            field=source_field.api_name,
            operator=FieldRuleOperator.EQUAL,
            value='42',
            value_type=FieldRuleValueType.USER,
            api_name='group-and-usr-only',
        )

        # act
        FieldRuleCheckService(ruleset.field, user.timezone).apply_rulesets(
            [ruleset],
            fields_by_api_name=field_map(source_field, target_field),
        )

        # assert
        assert target_field.is_hidden is True

    def test_show_rule__group_type__group_id_is_visible(self):

        """ value_type=group matches group_id and ignores user_id. """

        # arrange
        account = create_test_account()
        user = create_test_owner(account=account)
        workflow = create_test_workflow(user=user, tasks_count=1)
        task = workflow.tasks.first()
        source_field = TaskField.objects.create(
            name='User Source',
            api_name='user-source',
            type=FieldType.USER,
            group_id=42,
            user_id=user.id,
            workflow=workflow,
            task=task,
            account=account,
        )
        target_field = TaskField.objects.create(
            name='Target Field',
            api_name='target-field',
            type=FieldType.STRING,
            workflow=workflow,
            task=task,
            account=account,
            is_hidden=True,
        )
        ruleset = FieldRuleSet.objects.create(
            account=account,
            workflow=workflow,
            field=target_field,
            name='Show when group is 42',
            type=FieldRuleType.SHOW,
            order=1,
            api_name='ruleset-grp-only',
        )
        group_or = FieldRuleGroupOr.objects.create(
            account=account,
            workflow=workflow,
            ruleset=ruleset,
            api_name='group-or-grp-only',
        )
        FieldRuleGroupAnd.objects.create(
            account=account,
            workflow=workflow,
            group_or=group_or,
            field=source_field.api_name,
            operator=FieldRuleOperator.EQUAL,
            value='42',
            value_type=FieldRuleValueType.GROUP,
            api_name='group-and-grp-only',
        )

        # act
        FieldRuleCheckService(ruleset.field, user.timezone).apply_rulesets(
            [ruleset],
            fields_by_api_name=field_map(source_field, target_field),
        )

        # assert
        assert target_field.is_hidden is False
