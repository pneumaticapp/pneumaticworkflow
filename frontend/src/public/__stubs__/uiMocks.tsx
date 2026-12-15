import * as React from 'react';

type TSelectMockOption = {
  apiName?: string;
  value?: string;
  label?: React.ReactNode;
  searchByText?: string;
};

export const SelectMock = (props: {
  options?: TSelectMockOption[];
  value?: TSelectMockOption | null;
  onChange?: (option: TSelectMockOption | null) => void;
  isDisabled?: boolean;
  isLoading?: boolean;
  isSearchable?: boolean;
  controlSize?: string;
  'aria-label'?: string;
  placeholder?: string;
}) => (
  <select
    aria-label={props['aria-label'] || 'operator'}
    data-testid={props.controlSize === 'sm' ? 'combinator-select' : 'ui-select'}
    data-is-loading={props.isLoading ? 'true' : 'false'}
    data-is-searchable={props.isSearchable ? 'true' : 'false'}
    disabled={props.isDisabled}
    value={props.value?.apiName ?? props.value?.value ?? ''}
    onChange={(event) => {
      const targetValue = event.target.value;
      const selectedOption = props.options?.find(
        (optionItem) => (optionItem.apiName ?? optionItem.value) === targetValue,
      );
      props.onChange?.(selectedOption || null);
    }}
  >
    {(props.placeholder || !props.value) && <option value="">{props.placeholder || ''}</option>}
    {props.options?.map((optionItem) => {
      const optionValue = optionItem.apiName ?? optionItem.value ?? '';
      const optionText =
        optionItem.searchByText || (typeof optionItem.label === 'string' ? optionItem.label : optionValue);
      return (
        <option key={optionValue} value={optionValue}>
          {optionText}
        </option>
      );
    })}
  </select>
);
