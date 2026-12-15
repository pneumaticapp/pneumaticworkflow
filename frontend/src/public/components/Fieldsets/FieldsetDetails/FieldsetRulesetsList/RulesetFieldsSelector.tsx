import * as React from 'react';

import { useIntl } from 'react-intl';

import { Select, Tooltip } from '../../../UI';
import { DeleteRoundIcon } from '../../../icons';

import type { TRulesetFieldsSelectorProps } from './types';

import { getFieldsTooltipText, updateRulesetFields, removeFieldFromRuleset } from './utils';

import styles from './FieldsetRulesets.css';

export const RulesetFieldsSelector = ({
  ruleSet,
  rulesets,
  fields,
  numericFields,
  onRulesetsChange,
  isReadOnly,
}: TRulesetFieldsSelectorProps) => {
  const { formatMessage } = useIntl();

  const selectedFieldApiNames = new Set(ruleSet.fields || []);
  const selectedFields = numericFields.filter((field) => selectedFieldApiNames.has(field.apiName));
  const fieldOptions = numericFields.map((field) => ({ value: field.apiName, label: field.name }));
  const selectedFieldOptions = fieldOptions.filter((option) => selectedFieldApiNames.has(option.value));

  const tooltipText = getFieldsTooltipText(fields.length > 0, numericFields.length > 0, formatMessage);

  return (
    <>
      <span className={styles['ruleset-card__label']}>{formatMessage({ id: 'fieldsets.rule-fields' })}</span>
      <Tooltip
        content={tooltipText}
        disabled={numericFields.length > 0 || isReadOnly}
        placement="top-start"
        containerClassName={styles['rule-fields-tooltip-wrapper']}
      >
        <div className={styles['rule-fields-selector']}>
          <Select
            controlSize="sm"
            controlVariant="accent"
            isSearchable={false}
            isMulti
            isDisabled={isReadOnly || numericFields.length === 0}
            title={formatMessage({ id: 'fieldsets.rule-fields-placeholder' })}
            noOptionsMessage={() => formatMessage({ id: 'fieldsets.no-fields' })}
            options={fieldOptions}
            value={selectedFieldOptions}
            onChange={(selected: { value: string; label: string }[] | null) =>
              updateRulesetFields({
                rulesets,
                rulesetApiName: ruleSet.apiName,
                fieldApiNames: (selected || []).map((option) => option.value),
                onRulesetsChange,
              })
            }
            onClear={
              ruleSet.fields?.length
                ? () =>
                    updateRulesetFields({
                      rulesets,
                      rulesetApiName: ruleSet.apiName,
                      fieldApiNames: [],
                      onRulesetsChange,
                    })
                : undefined
            }
          />
        </div>
      </Tooltip>

      {selectedFields.length > 0 && (
        <div className={styles['field-tags-list']}>
          {selectedFields.map((field) => (
            <span key={field.apiName} className={styles['field-tag']}>
              <span className={styles['field-tag__name']}>{field.name}</span>
              {!isReadOnly && (
                <button
                  type="button"
                  className={styles['field-tag__close']}
                  aria-label={formatMessage({ id: 'fieldsets.rule-delete' })}
                  onClick={() =>
                    removeFieldFromRuleset({
                      rulesets,
                      rulesetApiName: ruleSet.apiName,
                      fieldApiName: field.apiName,
                      onRulesetsChange,
                    })
                  }
                >
                  <DeleteRoundIcon width={14} height={14} />
                </button>
              )}
            </span>
          ))}
        </div>
      )}
    </>
  );
};
