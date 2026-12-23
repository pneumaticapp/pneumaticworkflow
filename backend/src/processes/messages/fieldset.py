from django.utils.text import format_lazy
from django.utils.translation import gettext_lazy as _

MSG_FS_0001 = _(
    'Cannot delete a fieldset template that is used in templates.',
)
MSG_FS_0002 = lambda value: format_lazy(
    _('The sum of the fields in this field set must equal "{value}".'),
    value=value,
)
MSG_FS_0003 = _(
    'Rule "Sum equal" requires all fields to be of type "number".',
)
MSG_FS_0004 = _('Rule "Sum equal" value must be a number.')
MSG_FS_0005 = lambda rule, field: format_lazy(
    _('field "{field}" not found in rule "{rule}".'),
    field=field,
    rule=rule,
)
MSG_FS_0006 = _(
    'The task with the specified "api_name" was not found in the template',
)
MSG_FS_0007 = _(
    'Either "task" or "kickoff" must be provided to create a fieldset.',
)
MSG_FS_0008 = _(
    'Shared fieldset template with the specified id was not found.',
)
MSG_FS_0009 = _(
    'Cannot change a fieldset template that is used in templates.',
)
MSG_FS_0010 = _('shared_fieldset_id is required for a template fieldset.')
MSG_FS_0011 = _('template_id is required for a template fieldset.')
MSG_FS_0012 = lambda values: format_lazy(
    _(
        'The sum of the fields in this field set must equal one of '
        'the following values: "{values}".',
    ),
    values=values,
)
MSG_FS_0013 = lambda name, api_name: format_lazy(
    _(
        'Task "{name}": The fieldset contains a duplicate api_name '
        '"{api_name}". Recreate the fieldset or change its api_name.',
    ),
    name=name,
    api_name=api_name,
)
MSG_FS_0014 = lambda name, api_name: format_lazy(
    _(
        'Task "{name}": The fieldset rule contains a duplicate api_name '
        '"{api_name}". Recreate the rule or change its api_name.',
    ),
    name=name,
    api_name=api_name,
)
MSG_FS_0015 = lambda name, field_name, api_name: format_lazy(
    _(
        'Task "{name}": Fieldset field "{field_name}" contains a duplicate '
        'api_name "{api_name}". '
        'Change the api_name or recreate the field.',
    ),
    name=name,
    field_name=field_name,
    api_name=api_name,
)
MSG_FS_0016 = lambda name, api_name: format_lazy(
    _(
        'Task "{name}": The fieldset field option contains a duplicate '
        'api_name "{api_name}". '
        'Recreate the option or change its api_name.',
    ),
    name=name,
    api_name=api_name,
)
MSG_FS_0017 = lambda value: format_lazy(
    _(
        'The sum of the fields in this field set '
        'must be greater than "{value}".',
    ),
    value=value,
)
MSG_FS_0018 = lambda value: format_lazy(
    _(
        'The sum of the fields in this field set '
        'must be less than "{value}".',
    ),
    value=value,
)
MSG_FS_0019 = lambda values: format_lazy(
    _(
        'The sum of the fields in this field set '
        'must be greater than one of '
        'the following values: "{values}".',
    ),
    values=values,
)
MSG_FS_0020 = lambda values: format_lazy(
    _(
        'The sum of the fields in this field set '
        'must be less than one of '
        'the following values: "{values}".',
    ),
    values=values,
)
MSG_FS_0021 = _('Validation rule failed.')
MSG_FS_0022 = _(
    'A sum rule requires at least one field.',
)
MSG_FS_0023 = lambda api_name: format_lazy(
    _('Duplicate ruleset api_name "{api_name}".'),
    api_name=api_name,
)
