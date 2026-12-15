import * as React from 'react';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import { RulesetFieldsSelector } from '../RulesetFieldsSelector';
import { intlMock } from '../../../../../__stubs__/intlMock';
import { makeFieldsetRuleset } from '../../../../../__stubs__/fieldsets.factory';
import { makeExtraField } from '../../../../../__stubs__/fields.factory';
import { EExtraFieldType } from '../../../../../types/template';
import { Select } from '../../../../UI';

function requireJestMock(value: unknown, label: string): jest.Mock {
  if (!jest.isMockFunction(value)) {
    throw new Error(`${label} is not a jest.Mock`);
  }
  return value;
}

jest.mock('react-intl', () => ({
  ...jest.requireActual('react-intl'),
  useIntl: () => intlMock,
}));

jest.mock('../../../../UI', () => ({
  Select: jest.fn(
    (props: {
      options: { value: string; label: string }[];
      value: { value: string; label: string }[];
      onChange: (vals: { value: string; label: string }[]) => void;
      onClear?: () => void;
      title?: React.ReactNode;
      isDisabled?: boolean;
    }) =>
      React.createElement(
        'div',
        {
          'data-testid': 'fields-select',
          'data-disabled': props.isDisabled ? 'true' : 'false',
        },
        React.createElement('span', { 'data-testid': 'select-placeholder' }, props.title),
        ...props.options.map((opt) =>
          React.createElement(
            'button',
            {
              key: opt.value,
              type: 'button',
              'data-testid': `select-option-${opt.value}`,
              onClick: () => {
                const current = props.value || [];
                const exists = current.some((item) => item.value === opt.value);
                const next = exists ? current.filter((item) => item.value !== opt.value) : [...current, opt];
                props.onChange(next);
              },
            },
            opt.label,
          ),
        ),
        props.onClear &&
          React.createElement(
            'button',
            {
              type: 'button',
              'data-testid': 'select-reset',
              onClick: props.onClear,
            },
            'Reset',
          ),
      ),
  ),
  Tooltip: jest.fn(
    ({ children, content, disabled }: { children: React.ReactNode; content: React.ReactNode; disabled?: boolean }) =>
      React.createElement(
        'div',
        {
          'data-testid': 'tooltip-wrapper',
          'data-tooltip-content': String(content),
          'data-tooltip-disabled': disabled ? 'true' : 'false',
        },
        children,
      ),
  ),
}));

jest.mock('../../../../icons', () => ({
  DeleteRoundIcon: () => React.createElement('span', { 'data-testid': 'delete-round-icon' }),
}));

describe('RulesetFieldsSelector component', () => {
  const mockOnRulesetsChange = jest.fn();
  const formatMsg = (id: string) => intlMock.formatMessage({ id });

  const numField1 = makeExtraField({
    apiName: 'num-1',
    name: 'Total',
    type: EExtraFieldType.Number,
  });
  const numField2 = makeExtraField({
    apiName: 'num-2',
    name: 'Discount',
    type: EExtraFieldType.Number,
  });
  const textField = makeExtraField({
    apiName: 'text-1',
    name: 'Comment',
    type: EExtraFieldType.String,
  });

  const allFields = [numField1, numField2, textField];
  const numericFields = [numField1, numField2];

  const defaultRuleSet = makeFieldsetRuleset({
    apiName: 'rule-set-1',
    fields: [],
  });

  beforeEach(() => {
    jest.clearAllMocks();
  });

  it('renders label and Select with placeholder', () => {
    render(
      <RulesetFieldsSelector
        ruleSet={defaultRuleSet}
        rulesets={[defaultRuleSet]}
        fields={allFields}
        numericFields={numericFields}
        onRulesetsChange={mockOnRulesetsChange}
      />,
    );

    expect(screen.getByText(formatMsg('fieldsets.rule-fields'))).toBeInTheDocument();
    expect(screen.getByTestId('select-placeholder')).toHaveTextContent(formatMsg('fieldsets.rule-fields-placeholder'));
  });

  it('passes isMulti and controlSize="sm" to Select', () => {
    render(
      <RulesetFieldsSelector
        ruleSet={defaultRuleSet}
        rulesets={[defaultRuleSet]}
        fields={allFields}
        numericFields={numericFields}
        onRulesetsChange={mockOnRulesetsChange}
      />,
    );

    const selectMock = requireJestMock(Select, 'Select');
    const lastProps = selectMock.mock.calls[selectMock.mock.calls.length - 1][0];
    expect(lastProps).toEqual(expect.objectContaining({ isMulti: true, controlSize: 'sm' }));
  });

  it('calls onRulesetsChange when selecting options in Select', () => {
    render(
      <RulesetFieldsSelector
        ruleSet={defaultRuleSet}
        rulesets={[defaultRuleSet]}
        fields={allFields}
        numericFields={numericFields}
        onRulesetsChange={mockOnRulesetsChange}
      />,
    );

    userEvent.click(screen.getByTestId('select-option-num-1'));

    expect(mockOnRulesetsChange).toHaveBeenCalledTimes(1);
    const updated = mockOnRulesetsChange.mock.calls[0][0];
    expect(updated[0].fields).toEqual(['num-1']);
  });

  it('calls onRulesetsChange with empty fields when onClear is called', () => {
    const rulesetWithFields = makeFieldsetRuleset({
      apiName: 'rule-set-1',
      fields: ['num-1'],
    });

    render(
      <RulesetFieldsSelector
        ruleSet={rulesetWithFields}
        rulesets={[rulesetWithFields]}
        fields={allFields}
        numericFields={numericFields}
        onRulesetsChange={mockOnRulesetsChange}
      />,
    );

    userEvent.click(screen.getByTestId('select-reset'));

    expect(mockOnRulesetsChange).toHaveBeenCalledTimes(1);
    const updated = mockOnRulesetsChange.mock.calls[0][0];
    expect(updated[0].fields).toEqual([]);
  });

  it('renders selected field tags and removes a field on tag close click', () => {
    const rulesetWithFields = makeFieldsetRuleset({
      apiName: 'rule-set-1',
      fields: ['num-1', 'num-2'],
    });

    render(
      <RulesetFieldsSelector
        ruleSet={rulesetWithFields}
        rulesets={[rulesetWithFields]}
        fields={allFields}
        numericFields={numericFields}
        onRulesetsChange={mockOnRulesetsChange}
      />,
    );

    expect(screen.getAllByText('Total').length).toBeGreaterThan(0);
    expect(screen.getAllByText('Discount').length).toBeGreaterThan(0);

    const deleteButtons = screen.getAllByRole('button', {
      name: formatMsg('fieldsets.rule-delete'),
    });
    expect(deleteButtons).toHaveLength(2);

    userEvent.click(deleteButtons[0]);

    expect(mockOnRulesetsChange).toHaveBeenCalledTimes(1);
    const updated = mockOnRulesetsChange.mock.calls[0][0];
    expect(updated[0].fields).toEqual(['num-2']);
  });

  it('disables Select and hides tag close buttons when isReadOnly=true', () => {
    const rulesetWithFields = makeFieldsetRuleset({
      apiName: 'rule-set-1',
      fields: ['num-1'],
    });

    render(
      <RulesetFieldsSelector
        ruleSet={rulesetWithFields}
        rulesets={[rulesetWithFields]}
        fields={allFields}
        numericFields={numericFields}
        onRulesetsChange={mockOnRulesetsChange}
        isReadOnly={true}
      />,
    );

    expect(screen.getByTestId('fields-select')).toHaveAttribute('data-disabled', 'true');
    expect(screen.queryByRole('button', { name: formatMsg('fieldsets.rule-delete') })).not.toBeInTheDocument();
  });

  it('disables Select and enables tooltip when numericFields is empty', () => {
    render(
      <RulesetFieldsSelector
        ruleSet={defaultRuleSet}
        rulesets={[defaultRuleSet]}
        fields={allFields}
        numericFields={[]}
        onRulesetsChange={mockOnRulesetsChange}
      />,
    );

    expect(screen.getByTestId('fields-select')).toHaveAttribute('data-disabled', 'true');
    expect(screen.getByTestId('tooltip-wrapper')).toHaveAttribute('data-tooltip-disabled', 'false');
  });
});
