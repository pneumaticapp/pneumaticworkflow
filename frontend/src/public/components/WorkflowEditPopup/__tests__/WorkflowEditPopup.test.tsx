import React from 'react';
import { render, screen, act } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { IntlProvider } from 'react-intl';
import { enMessages } from '../../../lang/locales/en_US';

import { WorkflowEditPopup } from '../WorkflowEditPopup';
import { EExtraFieldType, IExtraField } from '../../../types/template';
import { IFieldsetRuntime, EFieldRuleOperator, EFieldRuleType } from '../../../types/fieldset';
import { makeExtraField } from '../../../__stubs__/fields.factory';
import {
  makeFieldsetRuntime,
  makeFieldRuleShowGroupAnd,
  makeFieldRuleGroupOr,
  makeFieldRuleSet,
} from '../../../__stubs__/fieldsets.factory';
import { MergedOutputList } from '../../MergedOutputList';
import { RichText } from '../../RichText';
import { InputWithVariables } from '../../TemplateEdit/InputWithVariables';
import { intlMock } from '../../../__stubs__/intlMock';

jest.mock('react-dom', () => {
  const actual = jest.requireActual('react-dom');
  return {
    ...actual,
    default: { ...actual.default, createPortal: (el: React.ReactNode) => el },
  };
});

jest.mock('../../MergedOutputList', () => ({
  MergedOutputList: jest.fn(() => <div data-testid="merged-output-list" />),
}));

jest.mock('../../TemplateEdit/InputWithVariables', () => ({
  InputWithVariables: jest.fn(() => React.createElement('div')),
}));

jest.mock('../../TemplateEdit/TaskForm/utils/getTaskVariables', () => ({
  useWorkflowNameVariables: () => [],
}));

jest.mock('../../UI/DateFormat', () => ({
  DateFormat: () => 'mocked-date',
  DateFormatComponent: () => 'mocked-date',
}));

jest.mock('../../../utils/history', () => ({
  history: { location: { pathname: '/' }, push: jest.fn() },
}));

jest.mock('../../UI/Buttons/Button', () => ({
  Button: (props: { label: string; disabled?: boolean; type?: string; onClick?: () => void; isLoading?: boolean }) =>
    React.createElement(
      'button',
      {
        type: props.type || 'button',
        disabled: props.disabled,
      },
      props.label,
    ),
}));

jest.mock('../../UI', () => ({
  SectionTitle: ({ children }: { children: React.ReactNode }) => React.createElement('div', null, children),
}));

jest.mock('../../RichText', () => ({
  RichText: jest.fn(({ text }: { text: string }) => React.createElement('span', null, text)),
}));

jest.mock('../../icons', () => ({
  PlayLogoIcon: () => null,
}));

const makeField = (overrides: Partial<IExtraField> = {}) =>
  makeExtraField({
    apiName: `field-${Math.random()}`,
    ...overrides,
  });

const makeFieldset = (overrides: Partial<IFieldsetRuntime> & { fields: IExtraField[] }) =>
  makeFieldsetRuntime({
    name: 'Fieldset',
    ...overrides,
  });

const baseWorkflow = {
  id: 1,
  name: 'Test Workflow',
  description: '',
  wfNameTemplate: null,
  tasksCount: 1,
  performersCount: 1,
  kickoff: {
    description: '',
    fields: [],
    fieldsets: [],
  },
};

const baseProps = {
  timezone: 'UTC',
  isAdmin: false,
  isOpen: true,
  isLoading: false,
  accountId: 1,
  closeModal: jest.fn(),
  onRunWorkflow: jest.fn(),
};

const formatMsg = (id: string) => intlMock.formatMessage({ id });
const START_LABEL = formatMsg('templates.start-submit');

const renderWithIntl = (ui: React.ReactElement) =>
  render(
    <IntlProvider locale="en" messages={enMessages}>
      {ui}
    </IntlProvider>,
  );

describe('WorkflowEditPopup', () => {
  beforeEach(() => {
    jest.clearAllMocks();
  });

  it('renders MergedOutputList and passes fields and fieldsets', () => {
    const loadedFieldsets = [makeFieldset({ fields: [], order: 2 })];

    const workflow = {
      ...baseWorkflow,
      kickoff: {
        description: '',
        fields: [makeField({ apiName: 'field-1', order: 1 })],
        fieldsets: [],
      },
      loadedFieldsets,
    };

    renderWithIntl(<WorkflowEditPopup {...baseProps} workflow={workflow} />);

    expect(screen.queryByTestId('merged-output-list')).toBeInTheDocument();

    expect(MergedOutputList).toHaveBeenCalledTimes(1);
    expect(MergedOutputList).toHaveBeenCalledWith(
      expect.objectContaining({
        fields: expect.arrayContaining([expect.objectContaining({ apiName: 'field-1' })]),
        fieldsets: loadedFieldsets,
      }),
      expect.anything(),
    );
  });

  it('passes empty fieldsets when workflow has no loadedFieldsets', () => {
    const workflow = {
      ...baseWorkflow,
      kickoff: {
        description: '',
        fields: [makeField({ apiName: 'f1' })],
        fieldsets: [],
      },
    };

    renderWithIntl(<WorkflowEditPopup {...baseProps} workflow={workflow} />);

    expect(screen.queryByTestId('merged-output-list')).toBeInTheDocument();

    expect(MergedOutputList).toHaveBeenCalledTimes(1);
    expect(MergedOutputList).toHaveBeenCalledWith(
      expect.objectContaining({
        fieldsets: [],
      }),
      expect.anything(),
    );
  });

  it('filters out isHidden fields before passing to MergedOutputList', () => {
    const workflow = {
      ...baseWorkflow,
      kickoff: {
        description: '',
        fields: [
          makeField({ apiName: 'hidden', isHidden: true }),
          makeField({ apiName: 'visible-1', isHidden: false }),
          makeField({ apiName: 'visible-2' }),
        ],
        fieldsets: [],
      },
    };

    renderWithIntl(<WorkflowEditPopup {...baseProps} workflow={workflow} />);

    const callArgs = (MergedOutputList as jest.Mock).mock.calls[0][0];
    expect(callArgs.fields).toHaveLength(2);
    expect(callArgs.fields.map((f: IExtraField) => f.apiName)).toEqual(
      expect.arrayContaining(['visible-1', 'visible-2']),
    );
  });

  describe('Fieldsets: hidden-field filtering', () => {
    it('filters out isHidden fields inside fieldsets before passing to MergedOutputList', () => {
      const workflow = {
        ...baseWorkflow,
        kickoff: {
          description: '',
          fields: [],
          fieldsets: [],
        },
        loadedFieldsets: [
          makeFieldset({
            name: 'Group 1',
            fields: [
              makeField({ apiName: 'fieldset-hidden-1', isHidden: true }),
              makeField({ apiName: 'fieldset-visible-1', isHidden: false }),
            ],
          }),
        ],
      };

      renderWithIntl(<WorkflowEditPopup {...baseProps} workflow={workflow} />);

      const callArgs = (MergedOutputList as jest.Mock).mock.calls[0][0];
      expect(callArgs.fieldsets).toHaveLength(1);
      expect(callArgs.fieldsets[0].fields).toHaveLength(1);
      expect(callArgs.fieldsets[0].fields[0].apiName).toBe('fieldset-visible-1');
    });

    it('preserves fieldset structure with empty fields array if all internal fields are hidden', () => {
      const workflow = {
        ...baseWorkflow,
        kickoff: {
          description: '',
          fields: [],
          fieldsets: [],
        },
        loadedFieldsets: [
          makeFieldset({
            name: 'All Hidden Group',
            fields: [
              makeField({ apiName: 'fieldset-hidden-1', isHidden: true }),
              makeField({ apiName: 'fieldset-hidden-2', isHidden: true }),
            ],
          }),
        ],
      };

      renderWithIntl(<WorkflowEditPopup {...baseProps} workflow={workflow} />);

      const callArgs = (MergedOutputList as jest.Mock).mock.calls[0][0];
      expect(callArgs.fieldsets).toHaveLength(1);
      expect(callArgs.fieldsets[0].fields).toHaveLength(0);
    });
  });

  it('disables Start button when fieldset contains an empty required field', () => {
    const workflow = {
      ...baseWorkflow,
      kickoff: {
        description: '',
        fields: [makeField({ apiName: 'f1', value: 'filled' })],
        fieldsets: [],
      },
      loadedFieldsets: [
        makeFieldset({
          fields: [makeField({ apiName: 'fs-field-1', isRequired: true, value: '', order: 1 })],
          order: 1,
        }),
      ],
    };

    renderWithIntl(<WorkflowEditPopup {...baseProps} workflow={workflow} />);

    const startButton = screen.getByRole('button', { name: START_LABEL });
    expect(startButton).toBeDisabled();
  });

  it('enables Start button when all required fields including fieldsets are filled', () => {
    const workflow = {
      ...baseWorkflow,
      kickoff: {
        description: '',
        fields: [makeField({ apiName: 'f1', value: 'filled' })],
        fieldsets: [],
      },
      loadedFieldsets: [
        makeFieldset({
          fields: [makeField({ apiName: 'fs-field-1', isRequired: true, value: 'also filled', order: 1 })],
          order: 1,
        }),
      ],
    };

    renderWithIntl(<WorkflowEditPopup {...baseProps} workflow={workflow} />);

    const startButton = screen.getByRole('button', { name: START_LABEL });
    expect(startButton).not.toBeDisabled();
  });

  describe('Validation: hidden required fields do not block workflow start', () => {
    it('enables Start button when an empty required field in kickoff is hidden (isHidden: true)', () => {
      const workflow = {
        ...baseWorkflow,
        kickoff: {
          description: '',
          fields: [
            makeField({ apiName: 'f1', value: 'filled' }),
            makeField({ apiName: 'f-hidden-required', isRequired: true, isHidden: true, value: '' }),
          ],
          fieldsets: [],
        },
      };

      renderWithIntl(<WorkflowEditPopup {...baseProps} workflow={workflow} />);

      const startButton = screen.getByRole('button', { name: START_LABEL });
      expect(startButton).not.toBeDisabled();
    });

    it('enables Start button when an empty required field in fieldset is hidden (isHidden: true)', () => {
      const workflow = {
        ...baseWorkflow,
        kickoff: {
          description: '',
          fields: [makeField({ apiName: 'f1', value: 'filled' })],
          fieldsets: [],
        },
        loadedFieldsets: [
          makeFieldset({
            fields: [makeField({ apiName: 'fs-hidden-required', isRequired: true, isHidden: true, value: '' })],
          }),
        ],
      };

      renderWithIntl(<WorkflowEditPopup {...baseProps} workflow={workflow} />);

      const startButton = screen.getByRole('button', { name: START_LABEL });
      expect(startButton).not.toBeDisabled();
    });
  });

  it('passes showInsertButton=false to InputWithVariables', () => {
    renderWithIntl(<WorkflowEditPopup {...baseProps} workflow={baseWorkflow} />);

    expect(InputWithVariables as jest.Mock).toHaveBeenCalledTimes(1);
    expect(InputWithVariables as jest.Mock).toHaveBeenCalledWith(
      expect.objectContaining({ showInsertButton: false }),
      {},
    );
  });

  describe('Fieldsets: merge and validation', () => {
    it('onRunWorkflow receives kickoff.fields = kickoff fields + all fieldset fields on submit', () => {
      const kickoffField = makeField({ apiName: 'k1', value: 'kickoff-val' });
      const fsField1 = makeField({ apiName: 'fs1', value: 'fs-val-1' });
      const fsField2 = makeField({ apiName: 'fs2', value: 'fs-val-2' });

      const workflow = {
        ...baseWorkflow,
        kickoff: {
          description: '',
          fields: [kickoffField],
          fieldsets: [],
        },
        loadedFieldsets: [
          makeFieldset({ fields: [fsField1], order: 1 }),
          makeFieldset({ apiNameBinding: 'fs-2', fields: [fsField2], order: 2 }),
        ],
      };

      renderWithIntl(<WorkflowEditPopup {...baseProps} workflow={workflow} />);

      userEvent.click(screen.getByRole('button', { name: START_LABEL }));

      expect(baseProps.onRunWorkflow).toHaveBeenCalledTimes(1);
      expect(baseProps.onRunWorkflow).toHaveBeenCalledWith(
        expect.objectContaining({
          kickoff: expect.objectContaining({
            fields: expect.arrayContaining([
              expect.objectContaining({ apiName: 'k1' }),
              expect.objectContaining({ apiName: 'fs1' }),
              expect.objectContaining({ apiName: 'fs2' }),
            ]),
          }),
        }),
      );
    });

    it('editing a fieldset field via onEditFieldsetField is reflected in onRunWorkflow on submit', () => {
      const fsField = makeField({ apiName: 'fs-edit-1', value: 'old-value' });

      const workflow = {
        ...baseWorkflow,
        kickoff: { description: '', fields: [], fieldsets: [] },
        loadedFieldsets: [makeFieldset({ fields: [fsField], order: 1 })],
      };

      renderWithIntl(<WorkflowEditPopup {...baseProps} workflow={workflow} />);

      const mergedMock = MergedOutputList as jest.Mock;
      const lastCallProps = mergedMock.mock.calls[mergedMock.mock.calls.length - 1][0];

      act(() => {
        lastCallProps.onEditFieldsetField('fs-edit-1')({ value: 'new-value' });
      });

      userEvent.click(screen.getByRole('button', { name: START_LABEL }));

      expect(baseProps.onRunWorkflow).toHaveBeenCalledTimes(1);
      expect(baseProps.onRunWorkflow).toHaveBeenCalledWith(
        expect.objectContaining({
          kickoff: expect.objectContaining({
            fields: expect.arrayContaining([expect.objectContaining({ apiName: 'fs-edit-1', value: 'new-value' })]),
          }),
        }),
      );
    });

    it('Start is disabled when one of multiple fieldsets has an empty required field', () => {
      const workflow = {
        ...baseWorkflow,
        kickoff: { description: '', fields: [], fieldsets: [] },
        loadedFieldsets: [
          makeFieldset({
            apiNameBinding: 'fs-ok',
            fields: [makeField({ apiName: 'ok-field', isRequired: true, value: 'filled' })],
            order: 1,
          }),
          makeFieldset({
            apiNameBinding: 'fs-bad',
            fields: [makeField({ apiName: 'bad-field', isRequired: true, value: '' })],
            order: 2,
          }),
        ],
      };

      renderWithIntl(<WorkflowEditPopup {...baseProps} workflow={workflow} />);

      expect(screen.getByRole('button', { name: START_LABEL })).toBeDisabled();
    });

    it('renders MergedOutputList when kickoff fields are empty but fieldsets exist', () => {
      const workflow = {
        ...baseWorkflow,
        kickoff: { description: '', fields: [], fieldsets: [] },
        loadedFieldsets: [makeFieldset({ fields: [makeField({ apiName: 'fs-only-1' })], order: 1 })],
      };

      renderWithIntl(<WorkflowEditPopup {...baseProps} workflow={workflow} />);

      expect(screen.queryByTestId('merged-output-list')).toBeInTheDocument();

      const mergedMock = MergedOutputList as jest.Mock;
      expect(mergedMock).toHaveBeenCalledTimes(1);
      const lastCallProps = mergedMock.mock.calls[mergedMock.mock.calls.length - 1][0];
      expect(lastCallProps.fields).toHaveLength(0);
      expect(lastCallProps.fieldsets).toHaveLength(1);
    });
  });

  describe('Sub-workflow run', () => {
    it('keeps ancestorTaskId in the submitted payload, so the saga skips the redirect', () => {
      const workflow = { ...baseWorkflow, ancestorTaskId: 77 };

      renderWithIntl(<WorkflowEditPopup {...baseProps} workflow={workflow} />);

      userEvent.click(screen.getByRole('button', { name: START_LABEL }));

      expect(baseProps.onRunWorkflow).toHaveBeenCalledWith(expect.objectContaining({ ancestorTaskId: 77 }));
    });

    it('submits no ancestorTaskId for a standalone run', () => {
      renderWithIntl(<WorkflowEditPopup {...baseProps} workflow={baseWorkflow} />);

      userEvent.click(screen.getByRole('button', { name: START_LABEL }));

      expect(baseProps.onRunWorkflow).toHaveBeenCalledWith(
        expect.not.objectContaining({ ancestorTaskId: expect.anything() }),
      );
    });
  });

  describe('Template description', () => {
    it('renders template description via RichText', () => {
      const workflow = {
        ...baseWorkflow,
        description: '**Bold description**',
      };

      renderWithIntl(<WorkflowEditPopup {...baseProps} workflow={workflow} />);

      expect(RichText as jest.Mock).toHaveBeenCalledTimes(1);
      expect(RichText as jest.Mock).toHaveBeenCalledWith(expect.objectContaining({ text: '**Bold description**' }), {});
    });
  });

  describe('Field show rulesets: dynamic visibility when filling kickoff form', () => {
    it('dynamically shows and hides field in MergedOutputList when dependent field changes', () => {
      const triggerField = makeExtraField({ apiName: 'trigger-status', value: 'draft' });
      const showRuleset = makeFieldRuleSet({
        type: EFieldRuleType.Show,
        groupsOr: [
          makeFieldRuleGroupOr({
            groupsAnd: [
              makeFieldRuleShowGroupAnd({
                field: 'trigger-status',
                operator: EFieldRuleOperator.Equal,
                value: 'approved',
              }),
            ],
          }),
        ],
      });
      const conditionalField = makeExtraField({
        apiName: 'approved-notes',
        isHidden: true,
        rulesets: [showRuleset],
      });

      const workflow = {
        ...baseWorkflow,
        kickoff: {
          description: '',
          fields: [triggerField, conditionalField],
          fieldsets: [],
        },
        loadedFieldsets: [],
      };

      renderWithIntl(<WorkflowEditPopup {...baseProps} workflow={workflow} />);

      const mergedMock = MergedOutputList as jest.Mock;
      let lastCallProps = mergedMock.mock.calls[mergedMock.mock.calls.length - 1][0];

      expect(lastCallProps.fields).toHaveLength(1);
      expect(lastCallProps.fields[0].apiName).toBe('trigger-status');

      act(() => {
        lastCallProps.onEditField('trigger-status')({ value: 'approved' });
      });

      lastCallProps = mergedMock.mock.calls[mergedMock.mock.calls.length - 1][0];
      expect(lastCallProps.fields).toHaveLength(2);
      expect(lastCallProps.fields.map((f: IExtraField) => f.apiName)).toEqual(['trigger-status', 'approved-notes']);

      act(() => {
        lastCallProps.onEditField('trigger-status')({ value: 'rejected' });
      });

      lastCallProps = mergedMock.mock.calls[mergedMock.mock.calls.length - 1][0];
      expect(lastCallProps.fields).toHaveLength(1);
      expect(lastCallProps.fields[0].apiName).toBe('trigger-status');
    });

    it('hidden required field with show rule does not block start, but requires value when shown', () => {
      const triggerField = makeExtraField({ apiName: 'plan-type', value: 'free' });
      const showRuleset = makeFieldRuleSet({
        type: EFieldRuleType.Show,
        groupsOr: [
          makeFieldRuleGroupOr({
            groupsAnd: [
              makeFieldRuleShowGroupAnd({
                field: 'plan-type',
                operator: EFieldRuleOperator.Equal,
                value: 'enterprise',
              }),
            ],
          }),
        ],
      });
      const enterpriseLicenseField = makeExtraField({
        apiName: 'license-key',
        isRequired: true,
        value: '',
        isHidden: true,
        rulesets: [showRuleset],
      });

      const workflow = {
        ...baseWorkflow,
        kickoff: {
          description: '',
          fields: [triggerField, enterpriseLicenseField],
          fieldsets: [],
        },
        loadedFieldsets: [],
      };

      renderWithIntl(<WorkflowEditPopup {...baseProps} workflow={workflow} />);

      const startButton = screen.getByRole('button', { name: START_LABEL });
      expect(startButton).toBeEnabled();

      const mergedMock = MergedOutputList as jest.Mock;
      const lastCallProps = mergedMock.mock.calls[mergedMock.mock.calls.length - 1][0];

      act(() => {
        lastCallProps.onEditField('plan-type')({ value: 'enterprise' });
      });

      expect(startButton).toBeDisabled();

      act(() => {
        lastCallProps.onEditField('license-key')({ value: 'XYZ-12345' });
      });

      expect(startButton).toBeEnabled();
    });

    it('applies user timezone when evaluating date show rules across midnight', () => {
      const dateField = makeExtraField({
        apiName: 'start-date',
        type: EExtraFieldType.Date,
        value: 1718416800,
      });
      const showRuleset = makeFieldRuleSet({
        type: EFieldRuleType.Show,
        groupsOr: [
          makeFieldRuleGroupOr({
            groupsAnd: [
              makeFieldRuleShowGroupAnd({
                field: 'start-date',
                operator: EFieldRuleOperator.Equal,
                value: '1718380800',
              }),
            ],
          }),
        ],
      });
      const dependentField = makeExtraField({
        apiName: 'date-dependent-note',
        isHidden: true,
        rulesets: [showRuleset],
      });

      const workflow = {
        ...baseWorkflow,
        kickoff: {
          description: '',
          fields: [dateField, dependentField],
          fieldsets: [],
        },
        loadedFieldsets: [],
      };

      renderWithIntl(<WorkflowEditPopup {...baseProps} timezone="America/New_York" workflow={workflow} />);

      const mergedMock = MergedOutputList as jest.Mock;
      const lastCallProps = mergedMock.mock.calls[mergedMock.mock.calls.length - 1][0];
      expect(lastCallProps.fields.map((field: IExtraField) => field.apiName)).toEqual([
        'start-date',
        'date-dependent-note',
      ]);
    });
  });
});
