import * as React from 'react';
import { render, screen, fireEvent } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import { RulesetRuleItem } from '../RulesetRuleItem';
import { intlMock } from '../../../../../__stubs__/intlMock';
import { makeFieldsetRuleGroupAnd } from '../../../../../__stubs__/fieldsets.factory';
import { EFieldsetRulesetNumericOperator, ERuleCombinator, EFieldRuleType } from '../../../../../types/fieldset';
import { EExtraFieldType } from '../../../../../types/template';

const EMPTY_FIELD_OPTIONS: Array<{ apiName: string; name: string }> = [];

jest.mock('react-redux', () => ({
  useSelector: jest.fn(() => EMPTY_FIELD_OPTIONS),
  useDispatch: jest.fn(() => jest.fn()),
}));

jest.mock('../../../../UI', () => ({
  Tooltip: ({ children }: { children?: React.ReactNode }) => <>{children}</>,
  Select: (props: {
    options?: Array<{ apiName?: string; value?: string; label?: React.ReactNode }>;
    value?: { apiName?: string; value?: string; label?: React.ReactNode } | null;
    isDisabled?: boolean;
    controlSize?: string;
    placeholder?: string;
    className?: string;
    onChange?: (option: any) => void;
  }) => {
    const isCombinator = props.controlSize === 'sm';
    const isFieldSelect = Boolean(props.className && props.className.includes('rule-field-select'));
    return (
      <select
        aria-label={isCombinator ? 'combinator' : isFieldSelect ? 'field' : 'operator'}
        data-testid={isCombinator ? 'select-menu' : isFieldSelect ? 'field-select' : 'operator-select'}
        value={props.value?.apiName ?? props.value?.value ?? ''}
        disabled={props.isDisabled}
        onChange={(event) => {
          const targetValue = event.target.value;
          const picked = props.options?.find((opt) => (opt.apiName ?? opt.value) === targetValue);
          props.onChange?.(picked || null);
        }}
      >
        {(props.placeholder || !props.value) && <option value="">{props.placeholder || ''}</option>}
        {props.options?.map((option) => {
          const optionVal = option.apiName ?? option.value ?? '';
          return (
            <option key={optionVal} value={optionVal}>
              {typeof option.label === 'string' ? option.label : optionVal}
            </option>
          );
        })}
      </select>
    );
  },
}));

describe('RulesetRuleItem component', () => {
  const mockUpdateRule = jest.fn();
  const mockDeleteRule = jest.fn();
  const mockRegroupRules = jest.fn();

  const formatMsg = (id: string) => intlMock.formatMessage({ id });

  beforeEach(() => {
    jest.clearAllMocks();
  });

  it('renders rule values and operator selector correctly', () => {
    const groupAndRule = makeFieldsetRuleGroupAnd({
      apiName: 'g-and-1',
      operator: EFieldsetRulesetNumericOperator.SumEqual,
      value: '100',
    });

    render(
      <RulesetRuleItem
        groupAndRule={groupAndRule}
        groupOrApiName="g-or-1"
        groupOrIndex={0}
        groupAndIndex={0}
        ruleType={EFieldRuleType.Validator}
        fieldType={EExtraFieldType.Number}
        isReadOnly={false}
        updateRule={mockUpdateRule}
        deleteRule={mockDeleteRule}
        regroupRules={mockRegroupRules}
      />,
    );

    expect(screen.getByDisplayValue('100')).toBeInTheDocument();
    expect(screen.getByRole('combobox', { name: 'operator' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: formatMsg('fieldsets.rule-delete') })).toBeInTheDocument();
    expect(screen.queryByTestId('select-menu')).not.toBeInTheDocument();
  });

  it('renders combinator select for non-first rules and triggers regroupRules on change', () => {
    const groupAndRule = makeFieldsetRuleGroupAnd({
      apiName: 'g-and-2',
      operator: EFieldsetRulesetNumericOperator.SumEqual,
      value: '200',
    });

    render(
      <RulesetRuleItem
        groupAndRule={groupAndRule}
        groupOrApiName="g-or-1"
        groupOrIndex={0}
        groupAndIndex={1}
        ruleType={EFieldRuleType.Validator}
        fieldType={EExtraFieldType.Number}
        isReadOnly={false}
        updateRule={mockUpdateRule}
        deleteRule={mockDeleteRule}
        regroupRules={mockRegroupRules}
      />,
    );

    const combinatorSelect = screen.getByTestId('select-menu');
    expect(combinatorSelect).toBeInTheDocument();

    fireEvent.change(combinatorSelect, { target: { value: ERuleCombinator.Or } });

    expect(mockRegroupRules).toHaveBeenCalledWith({
      groupOrApiName: 'g-or-1',
      groupAndApiName: 'g-and-2',
      ruleCombinator: ERuleCombinator.Or,
    });
  });

  it('triggers updateRule on value change', () => {
    const groupAndRule = makeFieldsetRuleGroupAnd({
      apiName: 'g-and-1',
      operator: EFieldsetRulesetNumericOperator.SumEqual,
      value: '100',
    });

    render(
      <RulesetRuleItem
        groupAndRule={groupAndRule}
        groupOrApiName="g-or-1"
        groupOrIndex={0}
        groupAndIndex={0}
        ruleType={EFieldRuleType.Validator}
        fieldType={EExtraFieldType.Number}
        isReadOnly={false}
        updateRule={mockUpdateRule}
        deleteRule={mockDeleteRule}
        regroupRules={mockRegroupRules}
      />,
    );

    const input = screen.getByDisplayValue('100');
    fireEvent.change(input, { target: { value: '150' } });

    expect(mockUpdateRule).toHaveBeenCalledWith({
      groupOrApiName: 'g-or-1',
      groupAndApiName: 'g-and-1',
      ruleChanges: { value: '150' },
    });
  });

  it('triggers deleteRule on delete button click', () => {
    const groupAndRule = makeFieldsetRuleGroupAnd({
      apiName: 'g-and-1',
      operator: EFieldsetRulesetNumericOperator.SumEqual,
      value: '100',
    });

    render(
      <RulesetRuleItem
        groupAndRule={groupAndRule}
        groupOrApiName="g-or-1"
        groupOrIndex={0}
        groupAndIndex={0}
        ruleType={EFieldRuleType.Validator}
        fieldType={EExtraFieldType.Number}
        isReadOnly={false}
        updateRule={mockUpdateRule}
        deleteRule={mockDeleteRule}
        regroupRules={mockRegroupRules}
      />,
    );

    const deleteBtn = screen.getByRole('button', { name: formatMsg('fieldsets.rule-delete') });
    userEvent.click(deleteBtn);

    expect(mockDeleteRule).toHaveBeenCalledWith({
      groupOrApiName: 'g-or-1',
      groupAndApiName: 'g-and-1',
    });
  });

  it('renders field select and operator selector for Show ruleType', () => {
    const groupAndRule = {
      ...makeFieldsetRuleGroupAnd({
        apiName: 'g-and-1',
        operator: EFieldsetRulesetNumericOperator.SumEqual,
        value: '100',
      }),
      field: 'field-1',
    };

    const fieldRuleShowFieldOptions = [
      { apiName: 'field-1', name: 'Field 1' },
      { apiName: 'field-2', name: 'Field 2' },
    ];

    render(
      <RulesetRuleItem
        groupAndRule={groupAndRule}
        groupOrApiName="g-or-1"
        groupOrIndex={0}
        groupAndIndex={0}
        fieldRuleShowFieldOptions={fieldRuleShowFieldOptions}
        ruleType={EFieldRuleType.Show}
        fieldType={EExtraFieldType.Number}
        isReadOnly={false}
        updateRule={mockUpdateRule}
        deleteRule={mockDeleteRule}
        regroupRules={mockRegroupRules}
      />,
    );

    const fieldSelect = screen.getByTestId('field-select');
    expect(fieldSelect).toBeInTheDocument();
    expect(fieldSelect).toHaveValue('field-1');
    expect(screen.getByRole('combobox', { name: 'operator' })).toBeInTheDocument();
  });
});
