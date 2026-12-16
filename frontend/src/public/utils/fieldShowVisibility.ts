import moment from 'moment-timezone';

import type { IFieldRuleShowGroupAnd } from '../types/fieldset';
import { EFieldRuleOperator, EFieldRuleType, EFieldRuleValueType } from '../types/fieldset';
import type { IExtraField, TExtraFieldValue } from '../types/template';
import { EExtraFieldType } from '../types/template';
import { DATE_STRING_MOMENT_TEMPLATE, parseUnixSeconds } from './dateTime';

const getDayTimestamp = (rawValue: TExtraFieldValue | undefined, timezone?: string): number | null => {
  const unixSeconds = parseUnixSeconds(rawValue);
  if (unixSeconds !== null) {
    const zonedDate = moment.tz(unixSeconds * 1000, timezone || 'UTC');
    return zonedDate.isValid() ? Date.UTC(zonedDate.year(), zonedDate.month(), zonedDate.date()) / 1000 : null;
  }

  if (typeof rawValue !== 'string' || rawValue === '') {
    return null;
  }

  const englishDate = moment(rawValue, DATE_STRING_MOMENT_TEMPLATE, 'en', true);
  const parsedDate = englishDate.isValid() ? englishDate : moment(rawValue, DATE_STRING_MOMENT_TEMPLATE, 'ru', true);

  return parsedDate.isValid() ? Date.UTC(parsedDate.year(), parsedDate.month(), parsedDate.date()) / 1000 : null;
};

export const checkDependentFieldValue = (
  dependentField: IExtraField,
  operator: EFieldRuleOperator,
  expectedValue: string,
  valueType?: EFieldRuleValueType | null,
  timezone?: string,
): boolean => {
  if (dependentField.type === EExtraFieldType.User) {
    switch (operator) {
      case EFieldRuleOperator.Exist:
      case EFieldRuleOperator.NotExist: {
        const hasValue = Boolean(dependentField.userId || dependentField.groupId);
        return operator === EFieldRuleOperator.Exist ? hasValue : !hasValue;
      }

      case EFieldRuleOperator.Equal:
      case EFieldRuleOperator.NotEqual: {
        const selectedId = valueType === EFieldRuleValueType.Group ? dependentField.groupId : dependentField.userId;
        const isEqual = Boolean(selectedId) && String(selectedId) === expectedValue;
        return operator === EFieldRuleOperator.Equal ? isEqual : !isEqual;
      }

      default:
        return false;
    }
  }

  if (dependentField.type === EExtraFieldType.Date) {
    const fieldTimestamp = getDayTimestamp(dependentField.value, timezone);
    if (operator === EFieldRuleOperator.Exist || operator === EFieldRuleOperator.NotExist) {
      return operator === EFieldRuleOperator.Exist ? fieldTimestamp !== null : fieldTimestamp === null;
    }

    const expectedTimestamp = getDayTimestamp(expectedValue, timezone);
    switch (operator) {
      case EFieldRuleOperator.Equal:
      case EFieldRuleOperator.NotEqual: {
        const isEqual = fieldTimestamp !== null && fieldTimestamp === expectedTimestamp;
        return operator === EFieldRuleOperator.Equal ? isEqual : !isEqual;
      }

      case EFieldRuleOperator.GreaterThan:
      case EFieldRuleOperator.LessThan:
        return (
          fieldTimestamp !== null &&
          expectedTimestamp !== null &&
          (operator === EFieldRuleOperator.GreaterThan
            ? fieldTimestamp > expectedTimestamp
            : fieldTimestamp < expectedTimestamp)
        );

      default:
        return false;
    }
  }

  const { value, attachments } = dependentField;

  switch (operator) {
    case EFieldRuleOperator.Exist:
    case EFieldRuleOperator.NotExist: {
      const hasValue = Boolean(
        attachments?.length || (Array.isArray(value) ? value.length > 0 : Boolean(value && String(value).trim())),
      );
      return operator === EFieldRuleOperator.Exist ? hasValue : !hasValue;
    }

    case EFieldRuleOperator.Equal:
    case EFieldRuleOperator.NotEqual: {
      const isEqual = Array.isArray(value) ? value.length === 1 && value[0] === expectedValue : value === expectedValue;
      return operator === EFieldRuleOperator.Equal ? isEqual : !isEqual;
    }

    case EFieldRuleOperator.Contain:
    case EFieldRuleOperator.NotContain: {
      const isContain = Array.isArray(value)
        ? value.includes(expectedValue)
        : Boolean(value) && String(value).includes(expectedValue);
      return operator === EFieldRuleOperator.Contain ? isContain : !isContain;
    }

    case EFieldRuleOperator.GreaterThan:
      return Boolean(value && String(value).trim()) && Number(value) > Number(expectedValue);

    case EFieldRuleOperator.LessThan:
      return Boolean(value && String(value).trim()) && Number(value) < Number(expectedValue);

    default:
      return false;
  }
};

export const isFieldHidden = (field: IExtraField, fieldsMap: Map<string, IExtraField>, timezone?: string): boolean => {
  const showRulesets = field.rulesets?.filter((ruleset) => ruleset.type === EFieldRuleType.Show) ?? [];
  if (showRulesets.length === 0) {
    return Boolean(field.isHidden);
  }

  const hasMatchingShowRuleset = showRulesets.some((ruleset) =>
    ruleset.groupsOr.some((groupOr) =>
      groupOr.groupsAnd.every((groupAnd: IFieldRuleShowGroupAnd) => {
        const dependentField = fieldsMap.get(groupAnd.field);
        if (!dependentField) {
          return false;
        }
        return checkDependentFieldValue(
          dependentField,
          groupAnd.operator,
          groupAnd.value,
          groupAnd.valueType,
          timezone,
        );
      }),
    ),
  );

  if (hasMatchingShowRuleset) {
    return false;
  }

  return true;
};

const markHiddenFields = <TField extends IExtraField>(
  fieldList: TField[],
  fieldsMap: Map<string, IExtraField>,
  timezone?: string,
) =>
  fieldList.map((field) => ({
    ...field,
    isHidden: isFieldHidden(field, fieldsMap, timezone),
  }));

export const updateFieldsHidden = <TField extends IExtraField, TFieldset extends { fields: TField[] }>(
  fields: TField[],
  fieldsets: TFieldset[] = [],
  timezone?: string,
): {
  fields: TField[];
  fieldsets: TFieldset[];
} => {
  const fieldsMap = new Map<string, IExtraField>();
  fields.forEach((field) => fieldsMap.set(field.apiName, field));
  fieldsets.forEach((fieldset) => {
    fieldset.fields.forEach((field) => fieldsMap.set(field.apiName, field));
  });

  return {
    fields: markHiddenFields(fields, fieldsMap, timezone),
    fieldsets: fieldsets.map((fieldset) => ({
      ...fieldset,
      fields: markHiddenFields(fieldset.fields, fieldsMap, timezone),
    })),
  };
};

export const getVisibleFields = <TField extends IExtraField, TFieldset extends { fields: TField[] }>(
  fields: TField[],
  fieldsets: TFieldset[] = [],
): {
  visibleFields: TField[];
  visibleFieldsets: TFieldset[];
} => {
  return {
    visibleFields: fields.filter((field) => !field.isHidden),
    visibleFieldsets: fieldsets.map((fieldset) => ({
      ...fieldset,
      fields: fieldset.fields.filter((field) => !field.isHidden),
    })),
  };
};

export const getVisibleFieldsByShowRules = <TField extends IExtraField, TFieldset extends { fields: TField[] }>(
  fields: TField[],
  fieldsets: TFieldset[] = [],
  timezone?: string,
) => {
  const { fields: markedFields, fieldsets: markedFieldsets } = updateFieldsHidden(fields, fieldsets, timezone);
  return getVisibleFields(markedFields, markedFieldsets);
};
