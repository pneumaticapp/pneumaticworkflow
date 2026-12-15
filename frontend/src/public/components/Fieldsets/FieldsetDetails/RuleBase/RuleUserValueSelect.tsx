import React, { useMemo } from 'react';
import { useIntl } from 'react-intl';
import { useSelector } from 'react-redux';

import { EFieldRuleValueType } from '../../../../types/fieldset';
import { Select, UserSelectOption } from '../../../UI';
import { getUsers } from '../../../../redux/selectors/user';
import { getRegularGroupsList } from '../../../../redux/selectors/groups';
import { getNotDeletedUsers, getUserFullName } from '../../../../utils/users';
import type { IRuleUserValueSelectProps, TBuildUserDropdownOptionParams, TUserRuleDropdownOption } from './types';

import styles from '../FieldsetRulesetsList/FieldsetRulesets.css';

const buildUserDropdownOption = ({
  id,
  displayName,
  valueType,
  avatarUser,
}: TBuildUserDropdownOptionParams): TUserRuleDropdownOption => ({
  value: `${valueType}-${id}`,
  label: <UserSelectOption user={avatarUser} name={displayName} />,
  searchByText: displayName,
  rawValue: String(id),
  valueType,
});

export const RuleUserValueSelect = ({ value, valueType, isReadOnly, onChange }: IRuleUserValueSelectProps) => {
  const { formatMessage } = useIntl();
  const users = useSelector(getUsers);
  const groups = useSelector(getRegularGroupsList);

  const dropdownOptions = useMemo<TUserRuleDropdownOption[]>(() => {
    const groupOptions = groups.map((group) =>
      buildUserDropdownOption({
        id: group.id,
        displayName: group.name,
        valueType: EFieldRuleValueType.Group,
        avatarUser: { type: EFieldRuleValueType.Group },
      }),
    );
    const userOptions = getNotDeletedUsers(users || []).map((user) =>
      buildUserDropdownOption({
        id: user.id,
        displayName: getUserFullName(user),
        valueType: EFieldRuleValueType.User,
        avatarUser: user,
      }),
    );
    return [...groupOptions, ...userOptions];
  }, [groups, users]);

  const resolvedValueType = valueType || EFieldRuleValueType.User;
  const selectedOption =
    dropdownOptions.find((option) => option.rawValue === value && option.valueType === resolvedValueType) || null;
  const placeholderText = formatMessage({ id: 'templates.conditions.value-placeholder' });

  return (
    <div className={styles['rule-value-select']}>
      <Select
        className={styles['rule-value-select-inner']}
        options={dropdownOptions}
        value={selectedOption}
        isSearchable
        isClearable={false}
        placeholder={placeholderText}
        isDisabled={isReadOnly}
        filterOption={(option, inputValue) =>
          (option.data as TUserRuleDropdownOption).searchByText.toLowerCase().includes(inputValue.toLowerCase())
        }
        onChange={(pickedOption: TUserRuleDropdownOption | null) => {
          if (!pickedOption) return;
          onChange(pickedOption.rawValue, pickedOption.valueType);
        }}
      />
    </div>
  );
};
