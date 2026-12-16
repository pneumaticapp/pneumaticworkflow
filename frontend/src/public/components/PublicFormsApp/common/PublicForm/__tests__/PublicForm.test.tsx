import React from 'react';
import { render, screen, waitFor, act } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useDispatch, useSelector } from 'react-redux';

import { PublicForm } from '../PublicForm';
import { getPublicForm } from '../../../../../api/getPublicForm';
import { runPublicForm } from '../../../../../api/runPublicForm';
import { getNormalizedKickoff } from '../../../../../utils/mappers';
import { MergedOutputList } from '../../../../MergedOutputList';
import { NotificationManager } from '../../../../UI/Notifications';
import { makeExtraField } from '../../../../../__stubs__/fields.factory';
import {
  makeFieldsetBinding,
  makeFieldsetRuleset,
  makeFieldRuleShowGroupAnd,
  makeFieldRuleGroupOr,
  makeFieldRuleSet,
} from '../../../../../__stubs__/fieldsets.factory';
import { EExtraFieldType } from '../../../../../types/template';
import type { IExtraField, IExtraFieldSelectionAPI } from '../../../../../types/template';
import type { IPublicFormFieldResponse, IPublicFormFieldsetResponse } from '../../../../../types/publicForms';
import { IFieldsetRuntime, EFieldRuleOperator, EFieldRuleType } from '../../../../../types/fieldset';
import { intlMock } from '../../../../../__stubs__/intlMock';
import { logger } from '../../../../../utils/logger';

jest.mock('../../../../../api/getPublicForm', () => ({
  getPublicForm: jest.fn(),
}));

jest.mock('../../../../../api/runPublicForm', () => ({
  runPublicForm: jest.fn().mockResolvedValue({ redirectUrl: null }),
}));

jest.mock('../../../../../utils/mappers', () => ({
  getNormalizedKickoff: jest.fn((kickoff: { fields: IExtraField[] }) => {
    const result: Record<string, string> = {};
    for (const field of kickoff.fields) {
      result[field.apiName] = String(field.value || '');
    }
    return result;
  }),
}));

jest.mock('../../../../MergedOutputList', () => ({
  MergedOutputList: jest.fn(() => React.createElement('div', { 'data-testid': 'merged-output-list' })),
}));

jest.mock('../../../../UI/Buttons/Button', () => ({
  Button: (props: { label: string; disabled?: boolean; onClick?: () => void }) =>
    React.createElement(
      'button',
      {
        type: 'button',
        disabled: props.disabled,
        onClick: props.onClick,
      },
      props.label,
    ),
}));

jest.mock('../../../../UI/Typeography/Header', () => ({
  Header: ({ children }: { children: React.ReactNode }) => React.createElement('h1', null, children),
}));

jest.mock('../../../../RichText', () => ({
  RichText: ({ text }: { text: string }) => React.createElement('span', null, text),
}));

jest.mock('../../Copyright', () => ({
  Copyright: () => null,
}));

jest.mock('../../FormSkeleton', () => ({
  FormSkeleton: () => React.createElement('div', { 'data-testid': 'skeleton' }),
}));

jest.mock('../../../../../utils/getConfig', () => ({
  getPublicFormConfig: () => ({
    config: { recaptchaSecret: 'test-secret' },
  }),
  getBrowserConfigEnv: () => ({
    api: { urls: {} },
  }),
}));

jest.mock('react-google-recaptcha', () => ({
  __esModule: true,
  default: () => null,
}));

jest.mock('../../../../../constants/enviroment', () => ({
  isEnvCaptcha: false,
}));

jest.mock('../../../../../hooks/useShouldHideIntercom', () => ({
  useShouldHideIntercom: jest.fn(),
}));

jest.mock('../../../../../utils/logger', () => ({
  logger: { error: jest.fn(), info: jest.fn() },
}));

jest.mock('../../../../UI/Notifications', () => ({
  NotificationManager: { notifyApiError: jest.fn(), success: jest.fn(), warning: jest.fn() },
}));

const formatMsg = (id: string) => intlMock.formatMessage({ id });
const SUBMIT_LABEL = formatMsg('public-form.launch');

const makePublicFormResponse = (
  overrides: {
    fields?: IPublicFormFieldResponse[];
    fieldsets?: IPublicFormFieldsetResponse[];
  } = {},
) => ({
  accountId: 1,
  name: 'Test Form',
  description: '',
  showCaptcha: false,
  kickoff: {
    description: '',
    fields: overrides.fields || [],
    fieldsets: overrides.fieldsets || [],
  },
});

const makePublicFormFieldsetResponse = (
  overrides: Partial<IPublicFormFieldsetResponse> = {},
): IPublicFormFieldsetResponse => ({
  ...makeFieldsetBinding(),
  fields: [],
  ...overrides,
});

const getLastMergedOutputListProps = () => {
  const mock = MergedOutputList as jest.Mock;
  return mock.mock.calls[mock.mock.calls.length - 1][0] as {
    fields: IExtraField[];
    fieldsets: IFieldsetRuntime[];
    onEditField: (apiName: string) => (changedProps: Partial<IExtraField>) => void;
    onEditFieldsetField: (apiName: string) => (changedProps: Partial<IExtraField>) => void;
  };
};

describe('PublicForm', () => {
  beforeEach(() => {
    jest.clearAllMocks();
    (useDispatch as jest.Mock).mockReturnValue(jest.fn());
  });

  describe('Filtering fields by isHidden', () => {
    it('renders only visible fields from a mixed list', async () => {
      (getPublicForm as jest.Mock).mockResolvedValue(
        makePublicFormResponse({
          fields: [
            makeExtraField({ apiName: 'f1', isHidden: true }),
            makeExtraField({ apiName: 'f2', isHidden: false }),
            makeExtraField({ apiName: 'f3' }),
          ],
        }),
      );

      render(React.createElement(PublicForm, { type: 'shared' }));

      await waitFor(() => {
        expect(MergedOutputList).toHaveBeenCalled();
      });

      const props = getLastMergedOutputListProps();
      expect(props.fields).toHaveLength(2);
      expect(props.fields.map((field: IExtraField) => field.apiName)).toEqual(expect.arrayContaining(['f2', 'f3']));
    });
  });

  describe('Fieldsets: rendering', () => {
    it('passes fieldsets to MergedOutputList', async () => {
      const fieldset = makePublicFormFieldsetResponse({
        apiName: 'fs-1',
        fields: [makeExtraField({ apiName: 'fs-field-1', order: 1 })],
        order: 1,
      });

      (getPublicForm as jest.Mock).mockResolvedValue(
        makePublicFormResponse({
          fields: [makeExtraField({ apiName: 'k1', order: 0 })],
          fieldsets: [fieldset],
        }),
      );

      render(React.createElement(PublicForm, { type: 'shared' }));

      await waitFor(() => {
        expect(MergedOutputList).toHaveBeenCalled();
      });

      expect(MergedOutputList).toHaveBeenCalledTimes(1);
      expect(MergedOutputList).toHaveBeenCalledWith(
        expect.objectContaining({
          fieldsets: expect.arrayContaining([expect.objectContaining({ apiNameBinding: 'fs-1' })]),
        }),
        expect.anything(),
      );
    });
  });

  describe('Fieldsets: isHidden filtering', () => {
    it('filters out isHidden fields inside fieldsets', async () => {
      const fieldset = makePublicFormFieldsetResponse({
        fields: [
          makeExtraField({ apiName: 'fs-hidden', isHidden: true, order: 1 }),
          makeExtraField({ apiName: 'fs-visible', isHidden: false, order: 2 }),
          makeExtraField({ apiName: 'fs-default', order: 3 }),
        ],
        order: 1,
      });

      (getPublicForm as jest.Mock).mockResolvedValue(makePublicFormResponse({ fieldsets: [fieldset] }));

      render(React.createElement(PublicForm, { type: 'shared' }));

      await waitFor(() => {
        expect(MergedOutputList).toHaveBeenCalled();
      });

      const props = getLastMergedOutputListProps();
      const fieldsetFields = props.fieldsets[0].fields;
      expect(fieldsetFields).toHaveLength(2);
      expect(fieldsetFields.map((field: IExtraField) => field.apiName)).toEqual(
        expect.arrayContaining(['fs-visible', 'fs-default']),
      );
    });
  });

  describe('Fieldsets: validation', () => {
    it('disables Submit when fieldset has an empty required field', async () => {
      (getPublicForm as jest.Mock).mockResolvedValue(
        makePublicFormResponse({
          fields: [makeExtraField({ apiName: 'k1', value: 'filled' })],
          fieldsets: [
            makePublicFormFieldsetResponse({
              fields: [makeExtraField({ apiName: 'fs-req', isRequired: true, value: '', order: 1 })],
              order: 1,
            }),
          ],
        }),
      );

      render(React.createElement(PublicForm, { type: 'shared' }));

      const submitButton = await screen.findByRole('button', { name: SUBMIT_LABEL });
      expect(submitButton).toBeDisabled();
    });

    it('enables Submit when all required fieldset fields are filled', async () => {
      (getPublicForm as jest.Mock).mockResolvedValue(
        makePublicFormResponse({
          fields: [makeExtraField({ apiName: 'k1', value: 'filled' })],
          fieldsets: [
            makePublicFormFieldsetResponse({
              fields: [makeExtraField({ apiName: 'fs-req', isRequired: true, value: 'also filled', order: 1 })],
              order: 1,
            }),
          ],
        }),
      );

      render(React.createElement(PublicForm, { type: 'shared' }));

      const submitButton = await screen.findByRole('button', { name: SUBMIT_LABEL });
      expect(submitButton).not.toBeDisabled();
    });

    it('disables Submit when one of multiple fieldsets has an empty required field', async () => {
      (getPublicForm as jest.Mock).mockResolvedValue(
        makePublicFormResponse({
          fieldsets: [
            makePublicFormFieldsetResponse({
              apiName: 'fs-ok',
              fields: [makeExtraField({ apiName: 'ok-field', isRequired: true, value: 'filled', order: 1 })],
              order: 1,
            }),
            makePublicFormFieldsetResponse({
              apiName: 'fs-bad',
              fields: [makeExtraField({ apiName: 'bad-field', isRequired: true, value: '', order: 1 })],
              order: 2,
            }),
          ],
        }),
      );

      render(React.createElement(PublicForm, { type: 'shared' }));

      const submitButton = await screen.findByRole('button', { name: SUBMIT_LABEL });
      expect(submitButton).toBeDisabled();
    });
  });

  describe('Fieldsets: submit', () => {
    it('sends fieldset fields merged into kickoff on submit', async () => {
      (getPublicForm as jest.Mock).mockResolvedValue(
        makePublicFormResponse({
          fields: [makeExtraField({ apiName: 'k1', value: 'kickoff-val' })],
          fieldsets: [
            makePublicFormFieldsetResponse({
              fields: [makeExtraField({ apiName: 'fs1', value: 'fs-val', order: 1 })],
              order: 1,
            }),
          ],
        }),
      );

      render(React.createElement(PublicForm, { type: 'shared' }));

      const submitButton = await screen.findByRole('button', { name: SUBMIT_LABEL });
      userEvent.click(submitButton);

      await waitFor(() => {
        expect(runPublicForm).toHaveBeenCalledTimes(1);
      });

      expect(runPublicForm).toHaveBeenCalledWith(
        '',
        expect.objectContaining({
          k1: 'kickoff-val',
          fs1: 'fs-val',
        }),
      );
    });
  });

  describe('Fieldsets: editing', () => {
    it('updates fieldset field value via onEditFieldsetField', async () => {
      (getPublicForm as jest.Mock).mockResolvedValue(
        makePublicFormResponse({
          fieldsets: [
            makePublicFormFieldsetResponse({
              fields: [makeExtraField({ apiName: 'fs-edit-1', value: 'old-value', order: 1 })],
              order: 1,
            }),
          ],
        }),
      );

      render(React.createElement(PublicForm, { type: 'shared' }));

      await waitFor(() => {
        expect(MergedOutputList).toHaveBeenCalled();
      });

      const props = getLastMergedOutputListProps();

      act(() => {
        props.onEditFieldsetField('fs-edit-1')({ value: 'new-value' });
      });

      const submitButton = screen.getByRole('button', { name: SUBMIT_LABEL });
      userEvent.click(submitButton);

      await waitFor(() => {
        expect(runPublicForm).toHaveBeenCalledTimes(1);
      });

      expect(runPublicForm).toHaveBeenCalledWith(
        '',
        expect.objectContaining({
          'fs-edit-1': 'new-value',
        }),
      );
    });
  });

  describe('Submit: error handling', () => {
    it('forwards backend validation error message to notification', async () => {
      const backendError = {
        code: 'validation_error',
        message: 'The sum of the fields in this field set must equal "6"',
      };

      (getPublicForm as jest.Mock).mockResolvedValue(
        makePublicFormResponse({
          fields: [makeExtraField({ apiName: 'k1', value: 'filled' })],
        }),
      );
      (runPublicForm as jest.Mock).mockRejectedValue(backendError);

      render(React.createElement(PublicForm, { type: 'shared' }));

      const submitButton = await screen.findByRole('button', { name: SUBMIT_LABEL });
      userEvent.click(submitButton);

      await waitFor(() => {
        expect(NotificationManager.notifyApiError).toHaveBeenCalledTimes(1);
      });

      expect(NotificationManager.notifyApiError).toHaveBeenCalledWith(
        backendError,
        expect.objectContaining({
          message: 'The sum of the fields in this field set must equal "6"',
        }),
      );
    });
  });

  describe('Field show rulesets: dynamic visibility in public form', () => {
    it('dynamically shows hidden field when dependent form field is filled', async () => {
      const triggerField = makeExtraField({ apiName: 'pub-trigger', value: 'no' });
      const showRuleset = makeFieldRuleSet({
        type: EFieldRuleType.Show,
        groupsOr: [
          makeFieldRuleGroupOr({
            groupsAnd: [
              makeFieldRuleShowGroupAnd({
                field: 'pub-trigger',
                operator: EFieldRuleOperator.Equal,
                value: 'yes',
              }),
            ],
          }),
        ],
      });
      const conditionalField = makeExtraField({
        apiName: 'pub-details',
        isHidden: true,
        rulesets: [showRuleset],
      });

      (getPublicForm as jest.Mock).mockResolvedValue(
        makePublicFormResponse({
          fields: [triggerField, conditionalField],
        }),
      );

      render(React.createElement(PublicForm, { type: 'shared' }));

      await screen.findByRole('button', { name: SUBMIT_LABEL });

      const mergedMock = MergedOutputList as jest.Mock;
      let lastCallProps = mergedMock.mock.calls[mergedMock.mock.calls.length - 1][0];

      expect(lastCallProps.fields).toHaveLength(1);
      expect(lastCallProps.fields[0].apiName).toBe('pub-trigger');

      act(() => {
        lastCallProps.onEditField('pub-trigger')({ value: 'yes' });
      });

      lastCallProps = mergedMock.mock.calls[mergedMock.mock.calls.length - 1][0];
      expect(lastCallProps.fields).toHaveLength(2);
      expect(lastCallProps.fields.map((f: IExtraField) => f.apiName)).toEqual(['pub-trigger', 'pub-details']);
    });
  });

  describe('Fetch public form: error handling', () => {
    it('sets FormNotFound state and logs error via logger.info on failure', async () => {
      const apiError = new Error('Not found');
      (getPublicForm as jest.Mock).mockRejectedValue(apiError);

      render(React.createElement(PublicForm, { type: 'shared' }));

      const errorTitle = await screen.findByText(formatMsg('public-form.error-title'));
      expect(errorTitle).toBeInTheDocument();
      expect(screen.getByText(formatMsg('public-form.error-text'))).toBeInTheDocument();

      expect(logger.info).toHaveBeenCalledTimes(1);
      expect(logger.info).toHaveBeenCalledWith('Failed to fetch public form:', apiError);
      expect(logger.error).not.toHaveBeenCalled();
    });
  });

  describe('Normalizing API selections from GET /templates/public', () => {
    const rawSelections: IExtraFieldSelectionAPI[] = [
      { value: 'Yes', apiName: 'selection-1' },
      { value: 'From dataset', apiName: null },
    ];

    it('normalizes selection objects and null-apiName datasets to strings for kickoff.fields', async () => {
      const rawCheckboxField: IPublicFormFieldResponse = {
        ...makeExtraField({ apiName: 'checkbox-field', type: EExtraFieldType.Checkbox }),
        selections: rawSelections,
      };

      (getPublicForm as jest.Mock).mockResolvedValue(makePublicFormResponse({ fields: [rawCheckboxField] }));

      render(React.createElement(PublicForm, { type: 'shared' }));

      await screen.findByRole('button', { name: SUBMIT_LABEL });

      expect(MergedOutputList).toHaveBeenCalledTimes(1);
      const mergedProps = getLastMergedOutputListProps();
      expect(mergedProps.fields[0].selections).toEqual(['Yes', 'From dataset']);
    });

    it('normalizes selection objects and null-apiName datasets to strings for kickoff.fieldsets', async () => {
      const rawFieldsetField: IPublicFormFieldResponse = {
        ...makeExtraField({ apiName: 'fs-checkbox', type: EExtraFieldType.Checkbox, order: 1 }),
        selections: rawSelections,
      };
      const rawFieldset: IPublicFormFieldsetResponse = makePublicFormFieldsetResponse({
        order: 1,
        fields: [rawFieldsetField],
      });

      (getPublicForm as jest.Mock).mockResolvedValue(makePublicFormResponse({ fieldsets: [rawFieldset] }));

      render(React.createElement(PublicForm, { type: 'shared' }));

      await screen.findByRole('button', { name: SUBMIT_LABEL });

      expect(MergedOutputList).toHaveBeenCalledTimes(1);
      const mergedProps = getLastMergedOutputListProps();
      expect(mergedProps.fieldsets[0].fields[0].selections).toEqual(['Yes', 'From dataset']);
    });
  });

  describe('Mapping API fieldsets from GET /templates/public to runtime format', () => {
    it('maps apiName of each fieldset to apiNameBinding and drops apiName', async () => {
      const firstRawFieldset = makePublicFormFieldsetResponse({ apiName: 'fieldset-first' });
      const secondRawFieldset = makePublicFormFieldsetResponse({ apiName: 'fieldset-second' });

      (getPublicForm as jest.Mock).mockResolvedValue(
        makePublicFormResponse({ fieldsets: [firstRawFieldset, secondRawFieldset] }),
      );

      render(React.createElement(PublicForm, { type: 'shared' }));

      await screen.findByRole('button', { name: SUBMIT_LABEL });

      expect(MergedOutputList).toHaveBeenCalledTimes(1);
      const { fieldsets: mappedFieldsets } = getLastMergedOutputListProps();
      expect(mappedFieldsets.map((fieldset) => fieldset.apiNameBinding)).toEqual(['fieldset-first', 'fieldset-second']);
      expect(mappedFieldsets[0]).not.toHaveProperty('apiName');
      expect(mappedFieldsets[1]).not.toHaveProperty('apiName');
    });

    it('strips server-only sharedFieldsetId and rulesets fields', async () => {
      const rawFieldset = makePublicFormFieldsetResponse({
        apiName: 'fieldset-meta',
        rulesets: [makeFieldsetRuleset()],
      });

      (getPublicForm as jest.Mock).mockResolvedValue(makePublicFormResponse({ fieldsets: [rawFieldset] }));

      render(React.createElement(PublicForm, { type: 'shared' }));

      await screen.findByRole('button', { name: SUBMIT_LABEL });

      expect(MergedOutputList).toHaveBeenCalledTimes(1);
      const { fieldsets: mappedFieldsets } = getLastMergedOutputListProps();
      const [mappedFieldset] = mappedFieldsets;
      expect(mappedFieldset.apiNameBinding).toBe('fieldset-meta');
      expect(mappedFieldset).not.toHaveProperty('sharedFieldsetId');
      expect(mappedFieldset).not.toHaveProperty('rulesets');
    });
  });

  describe('Initializing default values for fieldset fields from GET /templates/public', () => {
    it('initializes default values by field type when fieldset fields arrive without value', async () => {
      const rawFieldset = makePublicFormFieldsetResponse({
        fields: [
          makeExtraField({ apiName: 'fs-url', type: EExtraFieldType.Url, value: undefined }),
          makeExtraField({ apiName: 'fs-number', type: EExtraFieldType.Number, value: undefined }),
          makeExtraField({ apiName: 'fs-checkbox', type: EExtraFieldType.Checkbox, value: undefined }),
          makeExtraField({ apiName: 'fs-file', type: EExtraFieldType.File, value: undefined, attachments: undefined }),
          makeExtraField({ apiName: 'fs-radio', type: EExtraFieldType.Radio, selections: ['Yes'], value: undefined }),
        ],
      });

      (getPublicForm as jest.Mock).mockResolvedValue(makePublicFormResponse({ fieldsets: [rawFieldset] }));

      render(React.createElement(PublicForm, { type: 'shared' }));

      await screen.findByRole('button', { name: SUBMIT_LABEL });

      expect(MergedOutputList).toHaveBeenCalledTimes(1);
      const { fieldsets: mappedFieldsets } = getLastMergedOutputListProps();
      expect(mappedFieldsets[0].fields).toEqual([
        expect.objectContaining({ apiName: 'fs-url', value: '' }),
        expect.objectContaining({ apiName: 'fs-number', value: '' }),
        expect.objectContaining({ apiName: 'fs-checkbox', value: [] }),
        expect.objectContaining({ apiName: 'fs-file', value: [], attachments: [] }),
        expect.objectContaining({ apiName: 'fs-radio', value: null }),
      ]);
    });

    it('passes empty string values for untouched url and number fieldset fields on submit', async () => {
      const rawFieldset = makePublicFormFieldsetResponse({
        fields: [
          makeExtraField({ apiName: 'fs-url', type: EExtraFieldType.Url, value: undefined }),
          makeExtraField({ apiName: 'fs-number', type: EExtraFieldType.Number, value: undefined }),
        ],
      });

      (getPublicForm as jest.Mock).mockResolvedValue(makePublicFormResponse({ fieldsets: [rawFieldset] }));

      render(React.createElement(PublicForm, { type: 'shared' }));

      const submitButton = await screen.findByRole('button', { name: SUBMIT_LABEL });
      userEvent.click(submitButton);

      await waitFor(() => {
        expect(runPublicForm).toHaveBeenCalledTimes(1);
      });

      expect(getNormalizedKickoff).toHaveBeenCalledTimes(1);
      expect(getNormalizedKickoff).toHaveBeenCalledWith(
        expect.objectContaining({
          fields: [
            expect.objectContaining({ apiName: 'fs-url', value: '' }),
            expect.objectContaining({ apiName: 'fs-number', value: '' }),
          ],
        }),
      );
    });
  });

  describe('date show rules with form timezone from store', () => {
    const defaultAuthState = { authUser: { timezone: undefined } };
    const newYorkAuthState = { authUser: { timezone: 'America/New_York' } };

    afterEach(() => {
      (useSelector as jest.Mock).mockImplementation((selector: (state: typeof defaultAuthState) => unknown) =>
        selector(defaultAuthState),
      );
    });

    it('shows dependent public form field when calendar day matches in form timezone', async () => {
      (useSelector as jest.Mock).mockImplementation((selector: (state: typeof newYorkAuthState) => unknown) =>
        selector(newYorkAuthState),
      );

      const dateShowRuleset = makeFieldRuleSet({
        type: EFieldRuleType.Show,
        groupsOr: [
          makeFieldRuleGroupOr({
            groupsAnd: [
              makeFieldRuleShowGroupAnd({
                field: 'public-date',
                operator: EFieldRuleOperator.Equal,
                value: '1718380800',
              }),
            ],
          }),
        ],
      });

      (getPublicForm as jest.Mock).mockResolvedValue(
        makePublicFormResponse({
          fields: [
            makeExtraField({ apiName: 'public-date', type: EExtraFieldType.Date, value: 1718416800 }),
            makeExtraField({ apiName: 'public-date-note', isHidden: true, rulesets: [dateShowRuleset] }),
          ],
        }),
      );

      render(React.createElement(PublicForm, { type: 'shared' }));

      await screen.findByRole('button', { name: SUBMIT_LABEL });

      const props = getLastMergedOutputListProps();
      expect(props.fields.map((field) => field.apiName)).toEqual(['public-date', 'public-date-note']);
    });
  });
});
