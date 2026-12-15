import React from 'react';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import { intlMock } from '../../../../__stubs__/intlMock';
import { makeExtraField } from '../../../../__stubs__/fields.factory';
import {
  makeFieldsetBindingClient,
  makeFieldsetField,
  makeFieldRuleSet,
  makeFieldRuleGroupOr,
  makeFieldRuleShowGroupAnd,
} from '../../../../__stubs__/fieldsets.factory';
import type { IExtraField, ITemplateKickoffClient, ITemplateClient } from '../../../../types/template';
import { EExtraFieldType } from '../../../../types/template';
import type { IFieldsetCatalogItem } from '../../../../types/fieldset';
import { EFieldRuleType, EFieldRuleOperator } from '../../../../types/fieldset';
import { ETemplateStatus } from '../../../../redux/template/types';

jest.mock('../../../../redux/selectors/templateValidation', () => ({
  getTemplateValidationErrors: () => [],
  getTemplateValidationBatchId: () => 0,
  getTemplateValidationFocusApiName: () => null,
}));

jest.mock('../../../../redux/selectors/fieldsets', () => ({
  getFieldsetsCatalogIsLoading: jest.fn(() => false),
}));

jest.mock('../../../../redux/actions', () => ({
  patchTemplate: jest.fn((payload: unknown) => ({ type: 'PATCH_TEMPLATE', payload })),
}));

jest.mock('../../../../hooks/useHashLink', () => ({
  useHashLink: jest.fn(),
}));

jest.mock('../../TaskForm/utils/getTaskVariables', () => ({
  useWorkflowNameVariables: jest.fn(() => []),
}));

jest.mock('../../ExtraFields/utils/useDatasetOptions', () => ({
  useDatasetOptions: jest.fn(() => []),
}));

jest.mock('../utils/getEmptyField', () => ({
  getEmptyField: jest.fn(),
}));

jest.mock('../../ExtraFields/utils/ExtraFieldsMap', () => ({
  ExtraFieldsMap: [{ id: 'string', label: 'String' }],
}));

jest.mock('../../ExtraFields/utils/ExtraFieldIcon', () => ({
  ExtraFieldIcon: (props: { id: string; onClick: () => void }) =>
    React.createElement('button', { type: 'button', onClick: props.onClick }, `Add field ${props.id}`),
}));

jest.mock('../../ExtraFields/utils/ExtraFieldsLabels', () => ({
  ExtraFieldsLabels: (props: { extraFields: { apiName: string }[] }) =>
    React.createElement(
      'div',
      { 'data-testid': 'extra-fields-labels' },
      props.extraFields.map((f) => React.createElement('span', { key: f.apiName }, f.apiName)),
    ),
}));

jest.mock('../../TaskOutputFlow/FieldsetIconPicker', () => ({
  FieldsetIconPicker: (props: {
    selectedFieldsetIds: number[];
    onSelectFieldset: (item: IFieldsetCatalogItem) => void;
    onRemoveFieldset: (sharedFieldsetId: number) => void;
  }) =>
    React.createElement(
      'div',
      { 'data-testid': 'fieldset-icon-picker' },
      React.createElement(
        'button',
        {
          type: 'button',
          'data-testid': 'add-fieldset-btn',
          onClick: () =>
            props.onSelectFieldset({
              id: 200,
              apiName: 'fs-new',
              name: 'New Set',
              description: '',
              fields: [],
              rules: [],
              order: 0,
              labelPosition: 'top',
              layout: 'vertical',
              title: '',
              usage: [],
            } as IFieldsetCatalogItem),
        },
        'Add fieldset New Set',
      ),
    ),
}));

jest.mock('../../TaskOutputFlow/MergedOutputRows', () => ({
  MergedOutputRows: (props: {
    onOpenFieldRules?: (fieldApiName: string) => void;
    onDeleteField?: (fieldApiName: string) => void;
    onDeleteFieldRuleset?: (fieldApiName: string, rulesetApiName: string) => void;
  }) =>
    React.createElement(
      'div',
      { 'data-testid': 'merged-rows' },
      props.onOpenFieldRules &&
        React.createElement(
          'button',
          { 'data-testid': 'open-field-rules-btn', onClick: () => props.onOpenFieldRules?.('field-1') },
          'Open field rules',
        ),
      props.onDeleteField &&
        React.createElement(
          'button',
          { type: 'button', onClick: () => props.onDeleteField?.('f-a') },
          'Delete field f-a',
        ),
      props.onDeleteFieldRuleset &&
        React.createElement(
          'button',
          { type: 'button', onClick: () => props.onDeleteFieldRuleset?.('field-1', 'ruleset-1') },
          'Delete ruleset field-1',
        ),
    ),
}));

jest.mock('../../../Fieldsets/FieldsetDetails/FieldRuleModal', () => ({
  FieldRuleModal: () => React.createElement('div', { 'data-testid': 'field-rule-modal' }),
}));

jest.mock('../../FieldsetOutputsPreview/FieldsetOutputsPreview', () => ({
  FieldsetOutputsPreview: (props: { fieldsets: { apiNameBinding: string; fields?: unknown[] }[] }) => {
    const groups = props.fieldsets.filter((fieldset) => fieldset.fields && fieldset.fields.length > 0);
    if (!groups.length) return null;
    return React.createElement(
      'div',
      { 'data-testid': 'fieldset-outputs-preview' },
      groups.map((fieldset) => React.createElement('span', { key: fieldset.apiNameBinding }, fieldset.apiNameBinding)),
    );
  },
}));

jest.mock('../KickoffMenu', () => ({
  KickoffMenu: (props: {
    isKickoffOpen: boolean;
    isClearDisabled: boolean;
    toggleKickoff: () => void;
    clearForm: () => void;
  }) =>
    React.createElement(
      'div',
      null,
      React.createElement(
        'button',
        {
          type: 'button',
          'data-testid': 'kickoff-toggle',
          onClick: props.toggleKickoff,
        },
        props.isKickoffOpen ? 'Close' : 'Open',
      ),
      React.createElement(
        'button',
        {
          type: 'button',
          'data-testid': 'kickoff-clear',
          disabled: props.isClearDisabled,
          onClick: props.clearForm,
        },
        'Clear',
      ),
    ),
}));

jest.mock('../KickoffShareForm', () => ({
  KickoffShareForm: () => null,
}));

jest.mock('../../InputWithVariables', () => ({
  InputWithVariables: () => null,
}));

jest.mock('../../../IntlMessages', () => ({
  IntlMessages: (props: { id: string }) => React.createElement('span', null, props.id),
}));

import { KickoffRedux } from '../KickoffRedux';
import { getEmptyField } from '../utils/getEmptyField';
import { useSelector } from 'react-redux';
import { getFieldsetsCatalogIsLoading } from '../../../../redux/selectors/fieldsets';

describe('KickoffRedux', () => {
  const makeField = (overrides: Partial<IExtraField> = {}) =>
    makeExtraField({
      name: 'Field 1',
      ...overrides,
    });

  const makeKickoff = (overrides: Partial<ITemplateKickoffClient> = {}): ITemplateKickoffClient => ({
    description: '',
    fields: [],
    fieldsets: [],
    ...overrides,
  });

  const makeTemplate = (kickoff: ITemplateKickoffClient): ITemplateClient =>
    ({
      id: 1,
      kickoff,
      wfNameTemplate: '',
    }) as unknown as ITemplateClient;

  const NEW_FIELD: IExtraField = makeExtraField({
    apiName: 'new-field',
    name: 'New Field',
    order: -1,
  });

  const renderKickoff = (params: { kickoff: ITemplateKickoffClient; setKickoff?: jest.Mock }) => {
    const setKickoff = params.setKickoff ?? jest.fn();

    (getFieldsetsCatalogIsLoading as jest.Mock).mockReturnValue(false);

    render(
      React.createElement(KickoffRedux, {
        template: makeTemplate(params.kickoff),
        intl: intlMock,
        accountId: 1,
        templateStatus: ETemplateStatus.Saved,
        setKickoff,
      }),
    );
    return { setKickoff };
  };

  const EMPTY_STATE = {};

  beforeEach(() => {
    jest.clearAllMocks();
    (getEmptyField as jest.Mock).mockReturnValue(NEW_FIELD);
    (useSelector as jest.Mock).mockImplementation((selector: unknown) =>
      (selector as (s: unknown) => unknown)(EMPTY_STATE),
    );
  });

  describe('collapsed kickoff: labels block', () => {
    it('renders FieldsetOutputsPreview when a fieldset binding has fields', () => {
      renderKickoff({
        kickoff: makeKickoff({
          fieldsets: [
            makeFieldsetBindingClient({
              apiNameBinding: 'fs-1',
              order: 0,
              fields: [makeFieldsetField({ apiName: 'fs-field-1' })],
            }),
          ],
        }),
      });

      expect(screen.getByTestId('fieldset-outputs-preview')).toBeInTheDocument();
      expect(screen.queryByTestId('extra-fields-labels')).not.toBeInTheDocument();
    });

    it('renders no labels block at all when no own fields and fieldset binding has empty fields', () => {
      renderKickoff({
        kickoff: makeKickoff({
          fieldsets: [makeFieldsetBindingClient({ apiNameBinding: 'fs-1', order: 0 })],
        }),
      });

      expect(screen.queryByTestId('fieldset-outputs-preview')).not.toBeInTheDocument();
      expect(screen.queryByTestId('extra-fields-labels')).not.toBeInTheDocument();
      expect(screen.getAllByRole('button', { name: 'Toggle expand' })).toHaveLength(1);
    });
  });

  describe('expanded kickoff: isFormEmpty accounts for fieldsets', () => {
    it('renders MergedOutputRows when only fieldsets are present (no own fields or description)', () => {
      renderKickoff({
        kickoff: makeKickoff({
          fieldsets: [makeFieldsetBindingClient({ apiNameBinding: 'fs-1', order: 0 })],
        }),
      });

      userEvent.click(screen.getByTestId('kickoff-toggle'));

      expect(screen.getByTestId('merged-rows')).toBeInTheDocument();
    });
  });

  describe('add fieldset', () => {
    it('calls setKickoff with the new fieldset added to the array', () => {
      const { setKickoff } = renderKickoff({
        kickoff: makeKickoff(),
      });

      userEvent.click(screen.getByTestId('kickoff-toggle'));
      userEvent.click(screen.getByTestId('add-fieldset-btn'));

      expect(setKickoff).toHaveBeenCalledTimes(1);
      expect(setKickoff).toHaveBeenCalledWith(
        expect.objectContaining({
          fieldsets: expect.arrayContaining([expect.objectContaining({ sharedFieldsetId: 200 })]),
        }),
      );
    });
  });

  describe('create field when fieldsets are connected', () => {
    it('calls setKickoff with updated fields AND fieldset order patches', () => {
      const { setKickoff } = renderKickoff({
        kickoff: makeKickoff({
          fieldsets: [makeFieldsetBindingClient({ apiNameBinding: 'fs-1', order: 0 })],
        }),
      });

      userEvent.click(screen.getByTestId('kickoff-toggle'));
      userEvent.click(screen.getByRole('button', { name: 'Add field string' }));

      expect(setKickoff).toHaveBeenCalledTimes(1);
      expect(setKickoff).toHaveBeenCalledWith(
        expect.objectContaining({
          fields: expect.arrayContaining([expect.objectContaining({ apiName: 'new-field' })]),
          fieldsets: expect.arrayContaining([expect.objectContaining({ apiNameBinding: 'fs-1' })]),
        }),
      );
    });
  });

  describe('clear kickoff', () => {
    it('calls setKickoff with empty fields AND empty fieldsets', () => {
      const { setKickoff } = renderKickoff({
        kickoff: makeKickoff({
          fields: [makeField({ apiName: 'f-1' })],
          fieldsets: [makeFieldsetBindingClient({ apiNameBinding: 'fs-1', order: 0 })],
          description: 'desc',
        }),
      });

      userEvent.click(screen.getByTestId('kickoff-clear'));

      expect(setKickoff).toHaveBeenCalledTimes(1);
      expect(setKickoff).toHaveBeenCalledWith(
        expect.objectContaining({
          fields: [],
          fieldsets: [],
          description: '',
        }),
      );
    });
  });

  describe('field rule modal integration', () => {
    it('passes onOpenFieldRules to MergedOutputRows and renders FieldRuleModal on click', () => {
      renderKickoff({
        kickoff: makeKickoff({
          fields: [makeField({ apiName: 'field-1', rulesets: [makeFieldRuleSet()] })],
        }),
      });

      userEvent.click(screen.getByTestId('kickoff-toggle'));

      expect(screen.getByTestId('open-field-rules-btn')).toBeInTheDocument();

      userEvent.click(screen.getByTestId('open-field-rules-btn'));

      expect(screen.getByTestId('field-rule-modal')).toBeInTheDocument();
    });

    it('does not render FieldRuleModal when no field is active', () => {
      renderKickoff({
        kickoff: makeKickoff({
          fields: [makeField({ apiName: 'field-1' })],
        }),
      });

      userEvent.click(screen.getByTestId('kickoff-toggle'));

      expect(screen.queryByTestId('field-rule-modal')).not.toBeInTheDocument();
    });
  });

  describe('field rules integration and ruleset cleanup on field deletion', () => {
    it('calls setKickoff with updated fields when deleting a field ruleset', () => {
      const fieldWithRules = makeField({
        apiName: 'field-1',
        type: EExtraFieldType.Text,
        rulesets: [
          makeFieldRuleSet({
            apiName: 'ruleset-1',
            type: EFieldRuleType.Show,
            groupsOr: [],
          }),
        ],
      });
      const { setKickoff } = renderKickoff({
        kickoff: makeKickoff({
          fields: [fieldWithRules],
        }),
      });

      userEvent.click(screen.getByTestId('kickoff-toggle'));
      userEvent.click(screen.getByRole('button', { name: 'Delete ruleset field-1' }));

      expect(setKickoff).toHaveBeenCalledTimes(1);
      expect(setKickoff).toHaveBeenCalledWith(
        expect.objectContaining({
          fields: expect.arrayContaining([
            expect.objectContaining({
              apiName: 'field-1',
              rulesets: [],
            }),
          ]),
        }),
      );
    });

    it('cleans up dependent rules from other fields via getFieldsWithFilteredRulesets when deleting a field', () => {
      const fieldA = makeField({ apiName: 'f-a', order: 0 });
      const fieldBWithRuleOnA = makeField({
        apiName: 'f-b',
        order: 1,
        rulesets: [
          makeFieldRuleSet({
            apiName: 'ruleset-b',
            type: EFieldRuleType.Show,
            groupsOr: [
              makeFieldRuleGroupOr({
                apiName: 'or-1',
                groupsAnd: [
                  makeFieldRuleShowGroupAnd({
                    apiName: 'and-1',
                    field: 'f-a',
                    operator: EFieldRuleOperator.Equal,
                    value: 'test',
                  }),
                ],
              }),
            ],
          }),
        ],
      });

      const { setKickoff } = renderKickoff({
        kickoff: makeKickoff({
          fields: [fieldA, fieldBWithRuleOnA],
        }),
      });

      userEvent.click(screen.getByTestId('kickoff-toggle'));
      userEvent.click(screen.getByRole('button', { name: 'Delete field f-a' }));

      expect(setKickoff).toHaveBeenCalledTimes(1);
      expect(setKickoff).toHaveBeenCalledWith(
        expect.objectContaining({
          fields: expect.arrayContaining([
            expect.objectContaining({
              apiName: 'f-b',
              rulesets: [],
            }),
          ]),
        }),
      );
      expect(setKickoff).not.toHaveBeenCalledWith(
        expect.objectContaining({
          fields: expect.arrayContaining([expect.objectContaining({ apiName: 'f-a' })]),
        }),
      );
    });
  });
});
