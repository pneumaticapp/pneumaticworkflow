import {
  checkDependentFieldValue,
  isFieldHidden,
  updateFieldsHidden,
  getVisibleFields,
  getVisibleFieldsByShowRules,
} from '../fieldShowVisibility';
import {
  EFieldRuleOperator,
  EFieldRuleType,
  EFieldRuleValueType,
  IFieldRuleGroupOr,
  IFieldRuleSet,
} from '../../types/fieldset';
import { EExtraFieldType, IExtraField } from '../../types/template';
import { makeExtraField } from '../../__stubs__/fields.factory';
import {
  makeFieldRuleShowGroupAnd,
  makeFieldRuleGroupOr,
  makeFieldRuleSet,
  makeFieldsetRuntime,
} from '../../__stubs__/fieldsets.factory';

describe('checkDependentFieldValue: conditions for individual operators', () => {
  describe('exist and not_exist operators', () => {
    it('correctly checks string fields for presence of value', () => {
      const fieldWithValue = makeExtraField({ value: 'text' });
      const fieldWithEmptyString = makeExtraField({ value: '' });
      const fieldWithNull = makeExtraField({ value: null });

      expect(checkDependentFieldValue(fieldWithValue, EFieldRuleOperator.Exist, '')).toBe(true);
      expect(checkDependentFieldValue(fieldWithEmptyString, EFieldRuleOperator.Exist, '')).toBe(false);
      expect(checkDependentFieldValue(fieldWithNull, EFieldRuleOperator.Exist, '')).toBe(false);

      expect(checkDependentFieldValue(fieldWithValue, EFieldRuleOperator.NotExist, '')).toBe(false);
      expect(checkDependentFieldValue(fieldWithEmptyString, EFieldRuleOperator.NotExist, '')).toBe(true);
    });

    it('correctly checks array fields for presence of value', () => {
      const fieldWithItems = makeExtraField({ value: ['option 1', 'option 2'] });
      const fieldEmptyArray = makeExtraField({ value: [] });

      expect(checkDependentFieldValue(fieldWithItems, EFieldRuleOperator.Exist, '')).toBe(true);
      expect(checkDependentFieldValue(fieldEmptyArray, EFieldRuleOperator.Exist, '')).toBe(false);
      expect(checkDependentFieldValue(fieldEmptyArray, EFieldRuleOperator.NotExist, '')).toBe(true);
    });

    it('correctly checks file fields for presence of attachments', () => {
      const fieldWithAttachments = makeExtraField({
        type: EExtraFieldType.File,
        attachments: [{ id: 'file-1', name: 'document.pdf', url: 'https://example.com/file', size: 1024 }],
      });
      const fieldWithoutAttachments = makeExtraField({
        type: EExtraFieldType.File,
        attachments: [],
        value: '',
      });

      expect(checkDependentFieldValue(fieldWithAttachments, EFieldRuleOperator.Exist, '')).toBe(true);
      expect(checkDependentFieldValue(fieldWithoutAttachments, EFieldRuleOperator.Exist, '')).toBe(false);
    });
  });

  describe('equal and not_equal operators', () => {
    it('compares numeric values', () => {
      const numberField = makeExtraField({ value: '100' });

      expect(checkDependentFieldValue(numberField, EFieldRuleOperator.Equal, '100')).toBe(true);
      expect(checkDependentFieldValue(numberField, EFieldRuleOperator.Equal, '99')).toBe(false);
      expect(checkDependentFieldValue(numberField, EFieldRuleOperator.NotEqual, '99')).toBe(true);
    });

    it('compares string values', () => {
      const stringField = makeExtraField({ value: 'in_progress' });

      expect(checkDependentFieldValue(stringField, EFieldRuleOperator.Equal, 'in_progress')).toBe(true);
      expect(checkDependentFieldValue(stringField, EFieldRuleOperator.Equal, 'completed')).toBe(false);
      expect(checkDependentFieldValue(stringField, EFieldRuleOperator.NotEqual, 'completed')).toBe(true);
    });

    it('returns false when field value is empty or null', () => {
      const emptyField = makeExtraField({ value: null });

      expect(checkDependentFieldValue(emptyField, EFieldRuleOperator.Equal, 'value')).toBe(false);
      expect(checkDependentFieldValue(emptyField, EFieldRuleOperator.NotEqual, 'value')).toBe(true);
    });

    it('evaluates equal operator for checkbox array values', () => {
      const singleMatchField = makeExtraField({ type: EExtraFieldType.Checkbox, value: ['Yes'] });
      const singleMismatchField = makeExtraField({ type: EExtraFieldType.Checkbox, value: ['No'] });
      const multipleSelectedField = makeExtraField({ type: EExtraFieldType.Checkbox, value: ['Yes', 'No'] });
      const emptyCheckboxField = makeExtraField({ type: EExtraFieldType.Checkbox, value: [] });

      expect(checkDependentFieldValue(singleMatchField, EFieldRuleOperator.Equal, 'Yes')).toBe(true);
      expect(checkDependentFieldValue(singleMismatchField, EFieldRuleOperator.Equal, 'Yes')).toBe(false);
      expect(checkDependentFieldValue(multipleSelectedField, EFieldRuleOperator.Equal, 'Yes')).toBe(false);
      expect(checkDependentFieldValue(emptyCheckboxField, EFieldRuleOperator.Equal, 'Yes')).toBe(false);
    });

    it('evaluates not_equal operator for checkbox array values', () => {
      const singleMatchField = makeExtraField({ type: EExtraFieldType.Checkbox, value: ['Yes'] });
      const singleMismatchField = makeExtraField({ type: EExtraFieldType.Checkbox, value: ['No'] });
      const multipleSelectedField = makeExtraField({ type: EExtraFieldType.Checkbox, value: ['Yes', 'No'] });
      const emptyCheckboxField = makeExtraField({ type: EExtraFieldType.Checkbox, value: [] });

      expect(checkDependentFieldValue(singleMatchField, EFieldRuleOperator.NotEqual, 'Yes')).toBe(false);
      expect(checkDependentFieldValue(singleMismatchField, EFieldRuleOperator.NotEqual, 'Yes')).toBe(true);
      expect(checkDependentFieldValue(multipleSelectedField, EFieldRuleOperator.NotEqual, 'Yes')).toBe(true);
      expect(checkDependentFieldValue(emptyCheckboxField, EFieldRuleOperator.NotEqual, 'Yes')).toBe(true);
    });
  });

  describe('contain and not_contain operators', () => {
    it('checks substring in string fields', () => {
      const stringField = makeExtraField({ value: 'document package received' });

      expect(checkDependentFieldValue(stringField, EFieldRuleOperator.Contain, 'package')).toBe(true);
      expect(checkDependentFieldValue(stringField, EFieldRuleOperator.Contain, 'rejected')).toBe(false);
      expect(checkDependentFieldValue(stringField, EFieldRuleOperator.NotContain, 'rejected')).toBe(true);
    });

    it('checks element presence in array', () => {
      const arrayField = makeExtraField({ value: ['red', 'green', 'blue'] });

      expect(checkDependentFieldValue(arrayField, EFieldRuleOperator.Contain, 'green')).toBe(true);
      expect(checkDependentFieldValue(arrayField, EFieldRuleOperator.Contain, 'yellow')).toBe(false);
      expect(checkDependentFieldValue(arrayField, EFieldRuleOperator.NotContain, 'yellow')).toBe(true);
    });

    it('returns false for contain when field value is null or undefined', () => {
      const nullField = makeExtraField({ value: null });
      const undefinedField = makeExtraField({ value: undefined });

      expect(checkDependentFieldValue(nullField, EFieldRuleOperator.Contain, 'null')).toBe(false);
      expect(checkDependentFieldValue(undefinedField, EFieldRuleOperator.Contain, 'undefined')).toBe(false);
      expect(checkDependentFieldValue(nullField, EFieldRuleOperator.NotContain, 'text')).toBe(true);
    });
  });

  describe('greater_than and less_than operators', () => {
    it('correctly compares numeric values', () => {
      const numberField = makeExtraField({ type: EExtraFieldType.Number, value: '25' });

      expect(checkDependentFieldValue(numberField, EFieldRuleOperator.GreaterThan, '20')).toBe(true);
      expect(checkDependentFieldValue(numberField, EFieldRuleOperator.GreaterThan, '25')).toBe(false);
      expect(checkDependentFieldValue(numberField, EFieldRuleOperator.GreaterThan, '30')).toBe(false);

      expect(checkDependentFieldValue(numberField, EFieldRuleOperator.LessThan, '30')).toBe(true);
      expect(checkDependentFieldValue(numberField, EFieldRuleOperator.LessThan, '25')).toBe(false);
      expect(checkDependentFieldValue(numberField, EFieldRuleOperator.LessThan, '20')).toBe(false);
    });

    it('returns false when numeric field value is empty string', () => {
      const emptyNumberField = makeExtraField({ type: EExtraFieldType.Number, value: '' });

      expect(checkDependentFieldValue(emptyNumberField, EFieldRuleOperator.GreaterThan, '10')).toBe(false);
      expect(checkDependentFieldValue(emptyNumberField, EFieldRuleOperator.LessThan, '10')).toBe(false);
    });

    it('returns false when numeric field value is null or undefined', () => {
      const nullField = makeExtraField({ type: EExtraFieldType.Number, value: null });

      expect(checkDependentFieldValue(nullField, EFieldRuleOperator.GreaterThan, '-5')).toBe(false);
      expect(checkDependentFieldValue(nullField, EFieldRuleOperator.LessThan, '100')).toBe(false);
    });
  });
});

describe('isFieldHidden: determining field visibility considering show rules', () => {
  it('returns field.isHidden when field has no show rulesets', () => {
    const visibleField = makeExtraField({ isHidden: false, rulesets: [] });
    const hiddenField = makeExtraField({ isHidden: true, rulesets: [] });

    expect(isFieldHidden(visibleField, new Map())).toBe(false);
    expect(isFieldHidden(hiddenField, new Map())).toBe(true);
  });

  it('computes field visibility when show rulesets are present', () => {
    const trigger = makeExtraField({ apiName: 'trigger', value: 'yes' });
    const fieldsMap = new Map<string, IExtraField>([['trigger', trigger]]);

    const showRuleset = makeFieldRuleSet({
      type: EFieldRuleType.Show,
      groupsOr: [
        makeFieldRuleGroupOr({
          groupsAnd: [
            makeFieldRuleShowGroupAnd({ field: 'trigger', operator: EFieldRuleOperator.Equal, value: 'yes' }),
          ],
        }),
      ],
    });

    const controlled = makeExtraField({ apiName: 'controlled', isHidden: true, rulesets: [showRuleset] });

    expect(isFieldHidden(controlled, fieldsMap)).toBe(false);

    trigger.value = 'no';
    expect(isFieldHidden(controlled, fieldsMap)).toBe(true);
  });

  it('returns true when show ruleset references a field missing from fieldsMap', () => {
    const showRuleset = makeFieldRuleSet({
      type: EFieldRuleType.Show,
      groupsOr: [
        makeFieldRuleGroupOr({
          groupsAnd: [
            makeFieldRuleShowGroupAnd({ field: 'missing-field', operator: EFieldRuleOperator.Equal, value: 'yes' }),
          ],
        }),
      ],
    });
    const controlled = makeExtraField({ apiName: 'controlled', isHidden: false, rulesets: [showRuleset] });

    expect(isFieldHidden(controlled, new Map())).toBe(true);
  });
});

describe('isFieldHidden: OR(AND(...)) formula evaluation logic', () => {
  it('returns true for ruleset with empty groupsOr', () => {
    const ruleset: IFieldRuleSet = makeFieldRuleSet({ type: EFieldRuleType.Show, groupsOr: [] });
    const field = makeExtraField({ apiName: 'target', rulesets: [ruleset] });
    const fieldsMap = new Map<string, IExtraField>([['target', field]]);
    expect(isFieldHidden(field, fieldsMap)).toBe(true);
  });

  it('requires ALL conditions in a single AND group to be met', () => {
    const fieldA = makeExtraField({ apiName: 'field-a', value: '10', type: EExtraFieldType.Number });
    const fieldB = makeExtraField({ apiName: 'field-b', value: '3', type: EExtraFieldType.Number });

    const andGroup: IFieldRuleGroupOr = makeFieldRuleGroupOr({
      groupsAnd: [
        makeFieldRuleShowGroupAnd({ field: 'field-a', operator: EFieldRuleOperator.Equal, value: '10' }),
        makeFieldRuleShowGroupAnd({ field: 'field-b', operator: EFieldRuleOperator.GreaterThan, value: '5' }),
      ],
    });
    const ruleset: IFieldRuleSet = makeFieldRuleSet({ type: EFieldRuleType.Show, groupsOr: [andGroup] });
    const targetField = makeExtraField({ apiName: 'target', rulesets: [ruleset] });
    const fieldsMap = new Map<string, IExtraField>([
      ['field-a', fieldA],
      ['field-b', fieldB],
      ['target', targetField],
    ]);

    expect(isFieldHidden(targetField, fieldsMap)).toBe(true);

    fieldB.value = '7';
    expect(isFieldHidden(targetField, fieldsMap)).toBe(false);
  });

  it('considers field visible if AT LEAST ONE OR group is met', () => {
    const statusField = makeExtraField({ apiName: 'status', value: 'pending' });

    const orGroup1: IFieldRuleGroupOr = makeFieldRuleGroupOr({
      groupsAnd: [
        makeFieldRuleShowGroupAnd({ field: 'status', operator: EFieldRuleOperator.Equal, value: 'approved' }),
      ],
    });
    const orGroup2: IFieldRuleGroupOr = makeFieldRuleGroupOr({
      groupsAnd: [makeFieldRuleShowGroupAnd({ field: 'status', operator: EFieldRuleOperator.Equal, value: 'pending' })],
    });
    const ruleset: IFieldRuleSet = makeFieldRuleSet({ groupsOr: [orGroup1, orGroup2] });
    const targetField = makeExtraField({ apiName: 'target', rulesets: [ruleset] });
    const fieldsMap = new Map<string, IExtraField>([
      ['status', statusField],
      ['target', targetField],
    ]);

    expect(isFieldHidden(targetField, fieldsMap)).toBe(false);
  });
});

describe('updateFieldsHidden + getVisibleFields: runtime form visibility synchronization', () => {
  it('recalculates kickoff and fieldset fields visibility without removing fieldset structure', () => {
    const categoryField = makeExtraField({ apiName: 'category', value: 'VIP' });
    const nameField = makeExtraField({ apiName: 'user-name', value: 'John', isHidden: false });

    const showRuleset = makeFieldRuleSet({
      type: EFieldRuleType.Show,
      groupsOr: [
        makeFieldRuleGroupOr({
          groupsAnd: [
            makeFieldRuleShowGroupAnd({ field: 'category', operator: EFieldRuleOperator.Equal, value: 'VIP' }),
          ],
        }),
      ],
    });

    const vipExtraField = makeExtraField({
      apiName: 'vip-pass',
      isHidden: true,
      rulesets: [showRuleset],
    });

    const fieldset = makeFieldsetRuntime({
      fields: [vipExtraField],
    });

    const updated1 = updateFieldsHidden([categoryField, nameField], [fieldset]);
    const visible1 = getVisibleFields(updated1.fields, updated1.fieldsets);
    expect(visible1.visibleFields).toHaveLength(2);
    expect(visible1.visibleFieldsets[0].fields).toHaveLength(1);
    expect(visible1.visibleFieldsets[0].fields[0].apiName).toBe('vip-pass');

    categoryField.value = 'Standard';
    const updated2 = updateFieldsHidden([categoryField, nameField], [fieldset]);
    const visible2 = getVisibleFields(updated2.fields, updated2.fieldsets);
    expect(visible2.visibleFields).toHaveLength(2);
    expect(visible2.visibleFieldsets).toHaveLength(1);
    expect(visible2.visibleFieldsets[0].fields).toHaveLength(0);
  });
});

describe('getVisibleFieldsByShowRules: wrapper for updateFieldsHidden + getVisibleFields', () => {
  it('returns only visible fields after applying show rulesets in a single call', () => {
    const triggerField = makeExtraField({ apiName: 'trigger', value: 'show' });
    const alwaysVisibleField = makeExtraField({ apiName: 'always-visible', isHidden: false });

    const showRuleset = makeFieldRuleSet({
      type: EFieldRuleType.Show,
      groupsOr: [
        makeFieldRuleGroupOr({
          groupsAnd: [
            makeFieldRuleShowGroupAnd({ field: 'trigger', operator: EFieldRuleOperator.Equal, value: 'show' }),
          ],
        }),
      ],
    });

    const conditionalField = makeExtraField({
      apiName: 'conditional',
      isHidden: true,
      rulesets: [showRuleset],
    });

    const fieldset = makeFieldsetRuntime({ fields: [conditionalField] });

    const result1 = getVisibleFieldsByShowRules([triggerField, alwaysVisibleField], [fieldset]);
    expect(result1.visibleFields).toHaveLength(2);
    expect(result1.visibleFieldsets[0].fields).toHaveLength(1);

    triggerField.value = 'hide';
    const result2 = getVisibleFieldsByShowRules([triggerField, alwaysVisibleField], [fieldset]);
    expect(result2.visibleFields).toHaveLength(2);
    expect(result2.visibleFieldsets[0].fields).toHaveLength(0);
  });
});

describe('checkDependentFieldValue: user field conditions', () => {
  it('compares userId for equal and not_equal operators when valueType is User', () => {
    const matchedUser = makeExtraField({
      type: EExtraFieldType.User,
      value: 'test@admin.com',
      userId: 1,
      groupId: null,
    });
    const otherUser = makeExtraField({ type: EExtraFieldType.User, value: 'bob@test.com', userId: 2, groupId: null });
    const sameIdGroup = makeExtraField({ type: EExtraFieldType.User, value: 'Group 1', userId: null, groupId: 1 });

    expect(checkDependentFieldValue(matchedUser, EFieldRuleOperator.Equal, '1', EFieldRuleValueType.User)).toBe(true);
    expect(checkDependentFieldValue(matchedUser, EFieldRuleOperator.NotEqual, '1', EFieldRuleValueType.User)).toBe(
      false,
    );
    expect(checkDependentFieldValue(otherUser, EFieldRuleOperator.Equal, '1', EFieldRuleValueType.User)).toBe(false);
    expect(checkDependentFieldValue(otherUser, EFieldRuleOperator.NotEqual, '1', EFieldRuleValueType.User)).toBe(true);
    expect(checkDependentFieldValue(sameIdGroup, EFieldRuleOperator.Equal, '1', EFieldRuleValueType.User)).toBe(false);
    expect(checkDependentFieldValue(sameIdGroup, EFieldRuleOperator.NotEqual, '1', EFieldRuleValueType.User)).toBe(
      true,
    );
  });

  it('compares groupId for equal and not_equal operators when valueType is Group', () => {
    const matchedGroup = makeExtraField({ type: EExtraFieldType.User, value: 'Sales', userId: 1, groupId: 42 });
    const otherGroup = makeExtraField({ type: EExtraFieldType.User, value: 'Support', userId: null, groupId: 7 });
    const sameIdUser = makeExtraField({
      type: EExtraFieldType.User,
      value: 'user@test.com',
      userId: 42,
      groupId: null,
    });

    expect(checkDependentFieldValue(matchedGroup, EFieldRuleOperator.Equal, '42', EFieldRuleValueType.Group)).toBe(
      true,
    );
    expect(checkDependentFieldValue(matchedGroup, EFieldRuleOperator.NotEqual, '42', EFieldRuleValueType.Group)).toBe(
      false,
    );
    expect(checkDependentFieldValue(otherGroup, EFieldRuleOperator.Equal, '42', EFieldRuleValueType.Group)).toBe(false);
    expect(checkDependentFieldValue(otherGroup, EFieldRuleOperator.NotEqual, '42', EFieldRuleValueType.Group)).toBe(
      true,
    );
    expect(checkDependentFieldValue(sameIdUser, EFieldRuleOperator.Equal, '42', EFieldRuleValueType.Group)).toBe(false);
    expect(checkDependentFieldValue(sameIdUser, EFieldRuleOperator.NotEqual, '42', EFieldRuleValueType.Group)).toBe(
      true,
    );
  });

  it('reads only userId for equal and not_equal when valueType is null or omitted', () => {
    const userField = makeExtraField({ type: EExtraFieldType.User, value: 'admin@test.com', userId: 1, groupId: null });
    const groupField = makeExtraField({ type: EExtraFieldType.User, value: 'Group 1', userId: null, groupId: 1 });

    expect(checkDependentFieldValue(userField, EFieldRuleOperator.Equal, '1', null)).toBe(true);
    expect(checkDependentFieldValue(userField, EFieldRuleOperator.Equal, '1')).toBe(true);
    expect(checkDependentFieldValue(groupField, EFieldRuleOperator.Equal, '1', null)).toBe(false);
    expect(checkDependentFieldValue(groupField, EFieldRuleOperator.NotEqual, '1', null)).toBe(true);
  });

  it('handles empty User fields with null and undefined ids across all operators', () => {
    const emptyNullField = makeExtraField({ type: EExtraFieldType.User, value: '', userId: null, groupId: null });
    const emptyUndefinedField = makeExtraField({
      type: EExtraFieldType.User,
      value: '',
      userId: undefined,
      groupId: undefined,
    });

    [emptyNullField, emptyUndefinedField].forEach((emptyField) => {
      expect(checkDependentFieldValue(emptyField, EFieldRuleOperator.Exist, '', null)).toBe(false);
      expect(checkDependentFieldValue(emptyField, EFieldRuleOperator.NotExist, '', null)).toBe(true);
      expect(checkDependentFieldValue(emptyField, EFieldRuleOperator.Equal, '1', EFieldRuleValueType.User)).toBe(false);
      expect(checkDependentFieldValue(emptyField, EFieldRuleOperator.NotEqual, '1', EFieldRuleValueType.User)).toBe(
        true,
      );
      expect(checkDependentFieldValue(emptyField, EFieldRuleOperator.Equal, '1', EFieldRuleValueType.Group)).toBe(
        false,
      );
      expect(checkDependentFieldValue(emptyField, EFieldRuleOperator.NotEqual, '1', EFieldRuleValueType.Group)).toBe(
        true,
      );
    });
  });

  it('checks presence via userId or groupId for exist and not_exist operators', () => {
    const userOnlyId = makeExtraField({ type: EExtraFieldType.User, value: '', userId: 5, groupId: null });
    const groupOnlyId = makeExtraField({ type: EExtraFieldType.User, value: '', userId: null, groupId: 9 });

    expect(checkDependentFieldValue(userOnlyId, EFieldRuleOperator.Exist, '', null)).toBe(true);
    expect(checkDependentFieldValue(userOnlyId, EFieldRuleOperator.NotExist, '', null)).toBe(false);
    expect(checkDependentFieldValue(groupOnlyId, EFieldRuleOperator.Exist, '', null)).toBe(true);
    expect(checkDependentFieldValue(groupOnlyId, EFieldRuleOperator.NotExist, '', null)).toBe(false);
  });

  it('returns false for unsupported operators on User fields', () => {
    const userField = makeExtraField({
      type: EExtraFieldType.User,
      value: 'test@admin.com',
      userId: 1,
      groupId: null,
    });

    expect(checkDependentFieldValue(userField, EFieldRuleOperator.Contain, 'admin', EFieldRuleValueType.User)).toBe(
      false,
    );
  });
});

describe('isFieldHidden and getVisibleFieldsByShowRules: User field show rules', () => {
  it('forwards valueType and switches field visibility between user and group with the same id', () => {
    const userShowRuleset = makeFieldRuleSet({
      type: EFieldRuleType.Show,
      groupsOr: [
        makeFieldRuleGroupOr({
          groupsAnd: [
            makeFieldRuleShowGroupAnd({
              field: 'assignee',
              operator: EFieldRuleOperator.Equal,
              value: '1',
              valueType: EFieldRuleValueType.User,
            }),
          ],
        }),
      ],
    });
    const groupShowRuleset = makeFieldRuleSet({
      type: EFieldRuleType.Show,
      groupsOr: [
        makeFieldRuleGroupOr({
          groupsAnd: [
            makeFieldRuleShowGroupAnd({
              field: 'assignee',
              operator: EFieldRuleOperator.Equal,
              value: '1',
              valueType: EFieldRuleValueType.Group,
            }),
          ],
        }),
      ],
    });

    const assigneeField = makeExtraField({
      apiName: 'assignee',
      type: EExtraFieldType.User,
      value: '',
      userId: null,
      groupId: null,
    });
    const userDependentField = makeExtraField({ apiName: 'for-user', isHidden: true, rulesets: [userShowRuleset] });
    const groupDependentField = makeExtraField({ apiName: 'for-group', isHidden: true, rulesets: [groupShowRuleset] });
    const fieldsMap = new Map<string, IExtraField>([['assignee', assigneeField]]);

    expect(isFieldHidden(userDependentField, fieldsMap)).toBe(true);
    expect(isFieldHidden(groupDependentField, fieldsMap)).toBe(true);

    assigneeField.value = 'test@admin.com';
    assigneeField.userId = 1;
    assigneeField.groupId = null;
    const afterUserSelect = getVisibleFieldsByShowRules([assigneeField, userDependentField, groupDependentField]);
    expect(afterUserSelect.visibleFields.map((field) => field.apiName)).toEqual(['assignee', 'for-user']);

    assigneeField.value = 'Group 1';
    assigneeField.userId = null;
    assigneeField.groupId = 1;
    const afterGroupSelect = getVisibleFieldsByShowRules([assigneeField, userDependentField, groupDependentField]);
    expect(afterGroupSelect.visibleFields.map((field) => field.apiName)).toEqual(['assignee', 'for-group']);
  });
});

describe('checkDependentFieldValue: date show rules', () => {
  it('returns true for equal operator when calendar day matches regardless of value type or time of day', () => {
    const morningField = makeExtraField({ type: EExtraFieldType.Date, value: 1797325200 });
    const epochField = makeExtraField({ type: EExtraFieldType.Date, value: 0 });

    expect(checkDependentFieldValue(morningField, EFieldRuleOperator.Equal, '1797379199', null, 'UTC')).toBe(true);
    expect(checkDependentFieldValue(epochField, EFieldRuleOperator.Equal, '0', null, 'UTC')).toBe(true);
    expect(checkDependentFieldValue(morningField, EFieldRuleOperator.Equal, '1797465599', null, 'UTC')).toBe(false);
  });

  it('returns expected result for not_equal operator on matching, different, and empty dates', () => {
    const selectedDateField = makeExtraField({ type: EExtraFieldType.Date, value: 1797325200 });
    const emptyDateField = makeExtraField({ type: EExtraFieldType.Date, value: '' });

    expect(checkDependentFieldValue(selectedDateField, EFieldRuleOperator.NotEqual, '1797379199', null, 'UTC')).toBe(
      false,
    );
    expect(checkDependentFieldValue(selectedDateField, EFieldRuleOperator.NotEqual, '1797465599', null, 'UTC')).toBe(
      true,
    );
    expect(checkDependentFieldValue(emptyDateField, EFieldRuleOperator.NotEqual, '1797379199', null, 'UTC')).toBe(true);
  });

  it('matches pre-populated store date strings in English and Russian locales with rule timestamp', () => {
    const englishStoreDateField = makeExtraField({ type: EExtraFieldType.Date, value: 'Jun 15, 2024' });
    const russianStoreDateField = makeExtraField({ type: EExtraFieldType.Date, value: 'июня 15, 2024' });

    expect(checkDependentFieldValue(englishStoreDateField, EFieldRuleOperator.Equal, '1718409600', null, 'UTC')).toBe(
      true,
    );
    expect(checkDependentFieldValue(russianStoreDateField, EFieldRuleOperator.Equal, '1718409600', null, 'UTC')).toBe(
      true,
    );
  });

  it('compares only calendar days for greater_than operator without false positives within the same day', () => {
    const lateSameDayField = makeExtraField({ type: EExtraFieldType.Date, value: 1797379199 });
    const nextDayField = makeExtraField({ type: EExtraFieldType.Date, value: 1797379200 });
    const emptyDateField = makeExtraField({ type: EExtraFieldType.Date, value: '' });

    expect(checkDependentFieldValue(lateSameDayField, EFieldRuleOperator.GreaterThan, '1797325200', null, 'UTC')).toBe(
      false,
    );
    expect(checkDependentFieldValue(nextDayField, EFieldRuleOperator.GreaterThan, '1797379199', null, 'UTC')).toBe(
      true,
    );
    expect(checkDependentFieldValue(emptyDateField, EFieldRuleOperator.GreaterThan, '1797325200', null, 'UTC')).toBe(
      false,
    );
  });

  it('compares only calendar days for less_than operator without false positives within the same day', () => {
    const earlySameDayField = makeExtraField({ type: EExtraFieldType.Date, value: 1797325200 });
    const previousDayField = makeExtraField({ type: EExtraFieldType.Date, value: 1797292799 });
    const emptyDateField = makeExtraField({ type: EExtraFieldType.Date, value: null });

    expect(checkDependentFieldValue(earlySameDayField, EFieldRuleOperator.LessThan, '1797379199', null, 'UTC')).toBe(
      false,
    );
    expect(checkDependentFieldValue(previousDayField, EFieldRuleOperator.LessThan, '1797325200', null, 'UTC')).toBe(
      true,
    );
    expect(checkDependentFieldValue(emptyDateField, EFieldRuleOperator.LessThan, '1797379199', null, 'UTC')).toBe(
      false,
    );
  });

  it('checks valid date presence for exist and not_exist operators including epoch 0 and overflow', () => {
    const epochDateField = makeExtraField({ type: EExtraFieldType.Date, value: 0 });
    const emptyDateField = makeExtraField({ type: EExtraFieldType.Date, value: '' });
    const invalidStringField = makeExtraField({ type: EExtraFieldType.Date, value: 'not-a-date' });
    const overflowNumberField = makeExtraField({ type: EExtraFieldType.Date, value: 1e20 });

    expect(checkDependentFieldValue(epochDateField, EFieldRuleOperator.Exist, '', null, 'UTC')).toBe(true);
    expect(checkDependentFieldValue(epochDateField, EFieldRuleOperator.NotExist, '', null, 'UTC')).toBe(false);

    [emptyDateField, invalidStringField, overflowNumberField].forEach((invalidField) => {
      expect(checkDependentFieldValue(invalidField, EFieldRuleOperator.Exist, '', null, 'UTC')).toBe(false);
      expect(checkDependentFieldValue(invalidField, EFieldRuleOperator.NotExist, '', null, 'UTC')).toBe(true);
    });
  });

  it('returns false for unsupported contain and not_contain operators on a date field', () => {
    const validDateField = makeExtraField({ type: EExtraFieldType.Date, value: 1718409600 });

    expect(checkDependentFieldValue(validDateField, EFieldRuleOperator.Contain, '2024', null, 'UTC')).toBe(false);
    expect(checkDependentFieldValue(validDateField, EFieldRuleOperator.NotContain, '2024', null, 'UTC')).toBe(false);
  });
});

describe('getVisibleFieldsByShowRules: date calendar day shift by user timezone', () => {
  it('toggles dependent field visibility when timezone shifts calendar day across midnight', () => {
    const dateShowRuleset = makeFieldRuleSet({
      type: EFieldRuleType.Show,
      groupsOr: [
        makeFieldRuleGroupOr({
          groupsAnd: [
            makeFieldRuleShowGroupAnd({
              field: 'event-date',
              operator: EFieldRuleOperator.Equal,
              value: '1718380800',
            }),
          ],
        }),
      ],
    });
    const dateField = makeExtraField({
      apiName: 'event-date',
      type: EExtraFieldType.Date,
      value: 1718416800,
    });
    const dependentField = makeExtraField({
      apiName: 'ny-evening-note',
      isHidden: true,
      rulesets: [dateShowRuleset],
    });

    const utcVisibility = getVisibleFieldsByShowRules([dateField, dependentField]);
    expect(utcVisibility.visibleFields.map((field) => field.apiName)).toEqual(['event-date']);

    const newYorkVisibility = getVisibleFieldsByShowRules([dateField, dependentField], [], 'America/New_York');
    expect(newYorkVisibility.visibleFields.map((field) => field.apiName)).toEqual(['event-date', 'ny-evening-note']);
  });
});

describe('checkDependentFieldValue: number show rules', () => {
  it('compares numbers numerically for equal operator and does not treat empty field as zero', () => {
    const trailingZeroField = makeExtraField({ type: EExtraFieldType.Number, value: '10.0' });
    const fractionField = makeExtraField({ type: EExtraFieldType.Number, value: '0.5' });
    const zeroNumberField = makeExtraField({ type: EExtraFieldType.Number, value: 0 });
    const emptyField = makeExtraField({ type: EExtraFieldType.Number, value: '' });
    const blankSpacesField = makeExtraField({ type: EExtraFieldType.Number, value: '   ' });
    const minusOnlyField = makeExtraField({ type: EExtraFieldType.Number, value: '-' });

    expect(checkDependentFieldValue(trailingZeroField, EFieldRuleOperator.Equal, '10')).toBe(true);
    expect(checkDependentFieldValue(fractionField, EFieldRuleOperator.Equal, '.5')).toBe(true);
    expect(checkDependentFieldValue(zeroNumberField, EFieldRuleOperator.Equal, '0')).toBe(true);
    expect(checkDependentFieldValue(emptyField, EFieldRuleOperator.Equal, '0')).toBe(false);
    expect(checkDependentFieldValue(blankSpacesField, EFieldRuleOperator.Equal, '0')).toBe(false);
    expect(checkDependentFieldValue(minusOnlyField, EFieldRuleOperator.Equal, '0')).toBe(false);
  });

  it('returns expected result for not_equal operator on numerically equal, different, and empty values', () => {
    const trailingZeroField = makeExtraField({ type: EExtraFieldType.Number, value: '10.00' });
    const differentField = makeExtraField({ type: EExtraFieldType.Number, value: '10.5' });
    const emptyField = makeExtraField({ type: EExtraFieldType.Number, value: '' });
    const minusOnlyField = makeExtraField({ type: EExtraFieldType.Number, value: '-' });

    expect(checkDependentFieldValue(trailingZeroField, EFieldRuleOperator.NotEqual, '10')).toBe(false);
    expect(checkDependentFieldValue(differentField, EFieldRuleOperator.NotEqual, '10')).toBe(true);
    expect(checkDependentFieldValue(emptyField, EFieldRuleOperator.NotEqual, '0')).toBe(true);
    expect(checkDependentFieldValue(emptyField, EFieldRuleOperator.NotEqual, '')).toBe(false);
    expect(checkDependentFieldValue(minusOnlyField, EFieldRuleOperator.NotEqual, '10')).toBe(true);
  });

  it('treats 0 as present and rejects empty or incomplete minus for exist and not_exist operators', () => {
    const zeroNumberField = makeExtraField({ type: EExtraFieldType.Number, value: 0 });
    const zeroStringField = makeExtraField({ type: EExtraFieldType.Number, value: '0' });
    const emptyField = makeExtraField({ type: EExtraFieldType.Number, value: '' });
    const nullField = makeExtraField({ type: EExtraFieldType.Number, value: null });
    const minusOnlyField = makeExtraField({ type: EExtraFieldType.Number, value: '-' });

    expect(checkDependentFieldValue(zeroNumberField, EFieldRuleOperator.Exist, '')).toBe(true);
    expect(checkDependentFieldValue(zeroNumberField, EFieldRuleOperator.NotExist, '')).toBe(false);
    expect(checkDependentFieldValue(zeroStringField, EFieldRuleOperator.Exist, '')).toBe(true);

    [emptyField, nullField, minusOnlyField].forEach((invalidField) => {
      expect(checkDependentFieldValue(invalidField, EFieldRuleOperator.Exist, '')).toBe(false);
      expect(checkDependentFieldValue(invalidField, EFieldRuleOperator.NotExist, '')).toBe(true);
    });
  });

  it('returns false for unsupported contain and not_contain operators on a number field', () => {
    const validNumberField = makeExtraField({ type: EExtraFieldType.Number, value: '100' });

    expect(checkDependentFieldValue(validNumberField, EFieldRuleOperator.Contain, '10')).toBe(false);
    expect(checkDependentFieldValue(validNumberField, EFieldRuleOperator.NotContain, '10')).toBe(false);
  });
});

describe('checkDependentFieldValue: whitespace text values in show rules', () => {
  it('treats whitespace-only text fields as present for the exist operator', () => {
    const singleSpaceStringField = makeExtraField({ type: EExtraFieldType.String, value: ' ' });
    const multiSpaceTextField = makeExtraField({ type: EExtraFieldType.Text, value: '   ' });

    expect(checkDependentFieldValue(singleSpaceStringField, EFieldRuleOperator.Exist, '')).toBe(true);
    expect(checkDependentFieldValue(multiSpaceTextField, EFieldRuleOperator.Exist, '')).toBe(true);
  });

  it('returns false for the not_exist operator on whitespace-only text fields', () => {
    const singleSpaceStringField = makeExtraField({ type: EExtraFieldType.String, value: ' ' });
    const multiSpaceTextField = makeExtraField({ type: EExtraFieldType.Text, value: '   ' });

    expect(checkDependentFieldValue(singleSpaceStringField, EFieldRuleOperator.NotExist, '')).toBe(false);
    expect(checkDependentFieldValue(multiSpaceTextField, EFieldRuleOperator.NotExist, '')).toBe(false);
  });
});

describe('checkDependentFieldValue: removed file attachments in show rules', () => {
  it('treats a file field as empty when all attachments are marked as removed', () => {
    const fileWithRemovedOnly = makeExtraField({
      type: EExtraFieldType.File,
      value: [],
      attachments: [{ id: 'file-1', name: 'removed.pdf', url: 'https://example.com/1', size: 1024, isRemoved: true }],
    });

    expect(checkDependentFieldValue(fileWithRemovedOnly, EFieldRuleOperator.Exist, '')).toBe(false);
    expect(checkDependentFieldValue(fileWithRemovedOnly, EFieldRuleOperator.NotExist, '')).toBe(true);
  });

  it('treats a file field as filled when at least one attachment remains active', () => {
    const fileWithOneActive = makeExtraField({
      type: EExtraFieldType.File,
      value: ['[active.pdf](https://example.com/2)'],
      attachments: [
        { id: 'file-1', name: 'removed.pdf', url: 'https://example.com/1', size: 1024, isRemoved: true },
        { id: 'file-2', name: 'active.pdf', url: 'https://example.com/2', size: 2048, isRemoved: false },
      ],
    });

    expect(checkDependentFieldValue(fileWithOneActive, EFieldRuleOperator.Exist, '')).toBe(true);
    expect(checkDependentFieldValue(fileWithOneActive, EFieldRuleOperator.NotExist, '')).toBe(false);
  });
});
