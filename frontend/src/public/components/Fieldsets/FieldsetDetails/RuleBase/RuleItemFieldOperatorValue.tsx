import * as React from 'react';
import { useIntl } from 'react-intl';

import { Select } from '../../../UI';
import { RuleOperatorSelect } from './RuleOperatorSelect';
import { RuleValueInput } from './RuleValueInput';
import type { IRuleItemFieldOperatorValueProps } from './types';
import { isOperatorWithoutValue } from './utils';

import styles from '../FieldsetRulesetsList/FieldsetRulesets.css';

export const RuleItemFieldOperatorValue = ({
  groupAndRule,
  groupOrApiName,
  fieldRuleShowFieldOptions,
  isReadOnly,
  updateRule,
}: IRuleItemFieldOperatorValueProps) => {
  const { formatMessage } = useIntl();
  const { apiName: groupAndApiName, operator, value, valueType, field: fieldApiName } = groupAndRule;

  const fieldPlaceholderText = formatMessage({ id: 'fieldsets.field-rule.select-field-placeholder' });

  const selectedFieldOption = fieldRuleShowFieldOptions.find((option) => option.apiName === fieldApiName);
  const fieldOptions = fieldRuleShowFieldOptions.map((option) => ({
    ...option,
    value: option.apiName,
    label: option.name,
  }));
  const selectedFieldSelectOption = fieldOptions.find((option) => option.value === fieldApiName) || null;

  const isFieldSelectDisabled = isReadOnly;
  const isWithoutValue = isOperatorWithoutValue(operator);

  return (
    <>
      <Select
        className={styles['rule-field-select']}
        isDisabled={isFieldSelectDisabled}
        placeholder={fieldPlaceholderText}
        isSearchable={false}
        isClearable={false}
        options={fieldOptions}
        value={selectedFieldSelectOption}
        onChange={(option: (typeof fieldOptions)[number] | null) => {
          if (option && option.value !== fieldApiName) {
            updateRule({
              groupOrApiName,
              groupAndApiName,
              ruleChanges: {
                field: option.value,
                operator: null,
                value: '',
                ...(valueType && { valueType: null }),
              },
            });
          }
        }}
      />

      <RuleOperatorSelect
        fieldType={selectedFieldOption?.type}
        operator={operator}
        isReadOnly={isReadOnly}
        onChange={(newOperator) => {
          updateRule({
            groupOrApiName,
            groupAndApiName,
            ruleChanges: {
              operator: newOperator,
              ...(isOperatorWithoutValue(newOperator) ? { value: '', ...(valueType && { valueType: null }) } : {}),
            },
          });
        }}
      />

      {Boolean(operator) && !isWithoutValue && (
        <RuleValueInput
          fieldType={selectedFieldOption?.type}
          value={value}
          valueType={valueType}
          selections={selectedFieldOption?.selections}
          datasetId={selectedFieldOption?.datasetId}
          isReadOnly={isReadOnly}
          onChange={(selectedValue, selectedValueType) =>
            updateRule({
              groupOrApiName,
              groupAndApiName,
              ruleChanges: {
                value: selectedValue,
                ...(selectedValueType !== undefined && { valueType: selectedValueType }),
              },
            })
          }
        />
      )}
    </>
  );
};
