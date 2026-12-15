import * as React from 'react';
import { useState, useEffect } from 'react';
import { useIntl } from 'react-intl';
import classnames from 'classnames';

import { Select, Tooltip } from '../../../UI';
import { EFieldRuleType } from '../../../../types/fieldset';
import { RulesetRuleList, RulesetMessageInput } from '../RuleBase';
import { addRule, deleteRule, regroupRules, updateRule } from '../RuleBase/utils';
import { createEmptyFieldRule, createEmptyFieldRuleGroupOr } from './utils';
import type { IFieldRulesetBodyProps } from './types';

import fieldsetDetailsStyles from '../FieldsetDetails.css';
import rulesetStyles from '../FieldsetRulesetsList/FieldsetRulesets.css';

export function FieldRulesetBody({
  localRuleSet,
  fieldType,
  selections,
  datasetId,
  fieldRuleShowFieldOptions,
  onUpdateRuleSet,
}: IFieldRulesetBodyProps) {
  const { formatMessage } = useIntl();
  const [isTouchedName, setIsTouchedName] = useState(false);

  const { type, message, name } = localRuleSet;

  useEffect(() => {
    setIsTouchedName(false);
  }, [type]);

  const isNoOtherFields = (fieldRuleShowFieldOptions?.length ?? 0) === 0;

  const typeOptions: Array<{
    value: EFieldRuleType;
    label: React.ReactNode;
  }> = [
    {
      value: EFieldRuleType.Validator,
      label: formatMessage({ id: 'fieldsets.field-rule-modal.type-validator' }),
    },
    {
      value: EFieldRuleType.Show,
      label: isNoOtherFields ? (
        <Tooltip
          interactive={false}
          contentClassName={rulesetStyles['rule-field-tooltip']}
          content={formatMessage({ id: 'fieldsets.field-rule.no-other-fields-tooltip' })}
        >
          <span className={rulesetStyles['rule-option_disabled']}>
            {formatMessage({ id: 'fieldsets.field-rule-modal.type-show' })}
          </span>
        </Tooltip>
      ) : (
        formatMessage({ id: 'fieldsets.field-rule-modal.type-show' })
      ),
    },
  ];

  const selectedTypeOption = typeOptions.find((option) => option.value === type) ?? null;

  return (
    <>
      <span className={rulesetStyles['ruleset-card__label']}>
        {formatMessage({ id: 'fieldsets.field-rule-modal.name-label' })}
      </span>
      <input
        type="text"
        className={classnames(rulesetStyles['ruleset-message-input'], {
          [rulesetStyles['ruleset-message-input_error']]: isTouchedName && (!name || !name.trim()),
        })}
        value={name || ''}
        placeholder={formatMessage({ id: 'fieldsets.field-rule-modal.name-placeholder' })}
        onChange={(event) => {
          onUpdateRuleSet({ name: event.target.value });
        }}
        onFocus={() => setIsTouchedName(false)}
        onBlur={() => setIsTouchedName(true)}
      />
      <span className={rulesetStyles['ruleset-card__label']}>
        {formatMessage({ id: 'fieldsets.field-rule-modal.type-label' })}
      </span>
      <Select
        className={fieldsetDetailsStyles['settings-select']}
        isSearchable={false}
        options={typeOptions}
        value={selectedTypeOption}
        isOptionDisabled={(option) =>
          (option as { value: EFieldRuleType }).value === EFieldRuleType.Show && isNoOtherFields
        }
        onChange={(option: { value: EFieldRuleType; label: React.ReactNode } | null) => {
          if (!option || option.value === type) return;
          if (option.value === EFieldRuleType.Show && isNoOtherFields) return;
          const newType = option.value;
          setIsTouchedName(false);
          onUpdateRuleSet({
            type: newType,
            message: newType === EFieldRuleType.Validator ? '' : null,
            groupsOr: [createEmptyFieldRuleGroupOr()],
          });
        }}
      />
      {type === EFieldRuleType.Validator && (
        <RulesetMessageInput message={message} onChange={(newMessage) => onUpdateRuleSet({ message: newMessage })} />
      )}
      <RulesetRuleList
        ruleSet={localRuleSet}
        ruleType={type}
        fieldType={fieldType}
        selections={selections}
        datasetId={datasetId}
        fieldRuleShowFieldOptions={fieldRuleShowFieldOptions}
        addRule={() => onUpdateRuleSet(addRule(localRuleSet, () => createEmptyFieldRule()))}
        updateRule={({ groupOrApiName, groupAndApiName, ruleChanges }) =>
          onUpdateRuleSet(updateRule(localRuleSet, groupOrApiName, groupAndApiName, ruleChanges))
        }
        deleteRule={({ groupOrApiName, groupAndApiName }) =>
          onUpdateRuleSet(deleteRule(localRuleSet, groupOrApiName, groupAndApiName))
        }
        regroupRules={({ groupOrApiName, groupAndApiName, ruleCombinator }) =>
          onUpdateRuleSet(regroupRules(localRuleSet, groupOrApiName, groupAndApiName, ruleCombinator))
        }
      />
    </>
  );
}
