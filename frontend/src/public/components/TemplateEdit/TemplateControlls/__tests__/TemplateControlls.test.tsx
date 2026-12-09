import React from 'react';
import { useDispatch } from 'react-redux';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import { intlMock } from '../../../../__stubs__/intlMock';
import { TemplateControlls } from '../TemplateControlls';
import type { ITemplateControllsProps } from '../TemplateControlls';
import { ETemplateStatus } from '../../../../redux/template/types';
import { getRunnableWorkflow, loadDatasetsMap } from '../../utils/getRunnableWorkflow';
import { mapFieldsetBindingClientToRuntime } from '../../../../utils/mapFieldsetBindingClientToRuntime';
import { getTemplate } from '../../../../__stubs__/templates';
import { makeFieldsetBindingClient, makeFieldsetRuntime } from '../../../../__stubs__/fieldsets.factory';
import { collectTemplateValidationErrors } from '../../utils/collectTemplateValidationErrors';
import { setTemplateValidationErrors } from '../../../../redux/templateValidation/slice';
import type { ITemplateValidationError } from '../../../../redux/templateValidation/types';

jest.mock('../../../../utils/history', () => ({
  history: { push: jest.fn() },
  isCreateTemplate: jest.fn(() => false),
  checkSomeRouteMatchesLocation: jest.fn(() => false),
}));

jest.mock('../../InfoWarningsModal', () => ({
  InfoWarningsModal: () => null,
}));

jest.mock('react-router-dom', () => ({
  Link: ({ children }: { children: React.ReactNode }) => children,
}));

jest.mock('rc-switch', () => ({
  __esModule: true,
  default: (props: { checked?: boolean; onChange?: (value: boolean) => void }) =>
    React.createElement('button', {
      type: 'button',
      role: 'switch',
      'aria-checked': Boolean(props.checked),
      onClick: () => props.onChange?.(!props.checked),
    }),
}));

jest.mock('../../../icons', () => ({
  ActivityIcon: () => null,
  BoxesIcon: () => null,
  EnableIcon: () => null,
  TrashIcon: () => null,
  UnionIcon: () => null,
  WarningIcon: () => null,
}));

jest.mock('../../../IntlMessages', () => ({
  IntlMessages: (props: { id: string }) => React.createElement('span', null, props.id),
}));

jest.mock('../../../UI/ShowMore', () => ({
  ShowMore: () => null,
}));

jest.mock('../../../UI/Buttons/Button', () => ({
  Button: jest.fn((props: { label: string; onClick?: () => void; disabled?: boolean }) =>
    React.createElement('button', { type: 'button', onClick: props.onClick, disabled: props.disabled }, props.label),
  ),
}));

jest.mock('../../../UI/WarningPopup', () => ({
  WarningPopup: () => null,
}));

jest.mock('../../../UI/Notifications', () => ({
  NotificationManager: { warning: jest.fn() },
}));

jest.mock('../../TemplateOwners', () => ({
  TemplateOwners: () => null,
}));

jest.mock('../../TemplateViewers', () => ({
  TemplateViewers: () => null,
}));

jest.mock('../../TemplateStarters', () => ({
  TemplateStarters: () => null,
}));

jest.mock('../../../TemplateIntegrationsStats', () => ({
  useTemplateIntegrationsList: jest.fn(() => []),
}));

jest.mock('../../../Templates', () => ({
  checkShowDraftTemplateWarning: jest.fn(() => false),
}));

jest.mock('../../utils/getRunnableWorkflow', () => ({
  getRunnableWorkflow: jest.fn(),
  loadDatasetsMap: jest.fn(),
}));

jest.mock('../../../../utils/mapFieldsetBindingClientToRuntime', () => ({
  mapFieldsetBindingClientToRuntime: jest.fn(),
}));

jest.mock('../../utils/validateTemplate', () => ({
  validateTemplate: jest.fn(() => ({ commonWarnings: [], infoWarnings: [] })),
}));

jest.mock('../../utils/collectTemplateValidationErrors', () => ({
  collectTemplateValidationErrors: jest.fn(() => []),
}));

jest.mock('../../../../utils/routes/getLinkToWorkflows', () => ({
  getLinkToWorkflows: jest.fn(() => '/'),
}));

jest.mock('../../../../utils/routes/getLinkToHighlightsByTemplate', () => ({
  getLinkToHighlightsByTemplate: jest.fn(() => '/'),
}));

describe('TemplateControlls — fieldset logic', () => {
  const makeProps = (overrides: Partial<ITemplateControllsProps> = {}) => ({
    template: getTemplate('5'),
    templateStatus: ETemplateStatus.Saved,
    isSubscribed: false,
    cloneTemplate: jest.fn(),
    patchTemplate: jest.fn(),
    deleteTemplate: jest.fn(),
    openRunWorkflowModal: jest.fn(),
    onTemplateDeleted: jest.fn(),
    ...overrides,
  });

  const formatMsg = (id: string) => intlMock.formatMessage({ id });

  beforeEach(() => {
    jest.clearAllMocks();
  });

  it('clicking Run on an active saved template runs the chain mapFieldsets → loadDatasets → getRunnable → openModal', async () => {
    const openRunWorkflowModal = jest.fn();
    const runnableWorkflow = { kickoff: {}, tasks: [] };
    const mappedFieldset = makeFieldsetRuntime({ apiNameBinding: 'fs-1' });

    (mapFieldsetBindingClientToRuntime as jest.Mock).mockReturnValue(mappedFieldset);
    (loadDatasetsMap as jest.Mock).mockResolvedValue({});
    (getRunnableWorkflow as jest.Mock).mockReturnValue(runnableWorkflow);

    const template = getTemplate('5');
    template.isActive = true;
    template.kickoff = {
      description: '',
      fields: [],
      fieldsets: [makeFieldsetBindingClient({ apiNameBinding: 'fs-1' })],
    };

    render(
      React.createElement(
        TemplateControlls,
        makeProps({ template, openRunWorkflowModal, templateStatus: ETemplateStatus.Saved }),
      ),
    );

    userEvent.click(screen.getByRole('button', { name: formatMsg('templates.run-workflow') }));

    await waitFor(() => expect(openRunWorkflowModal).toHaveBeenCalledTimes(1));

    expect(loadDatasetsMap).toHaveBeenCalledTimes(1);
    expect(loadDatasetsMap).toHaveBeenCalledWith(template.kickoff, [mappedFieldset]);

    expect(getRunnableWorkflow).toHaveBeenCalledTimes(1);
    expect(getRunnableWorkflow).toHaveBeenCalledWith(template, {}, [mappedFieldset]);
    expect(openRunWorkflowModal).toHaveBeenCalledWith(runnableWorkflow);
  });

  it('stores located validation errors instead of enabling an invalid template', () => {
    const dispatch = jest.fn();
    (useDispatch as jest.Mock).mockReturnValue(dispatch);
    const validationError: ITemplateValidationError = {
      apiName: 'predicate-1',
      message: 'Fill in the condition',
      target: { taskUuid: 'task-uuid', section: null, elementApiName: 'predicate-1' },
      entitySnapshot: '{}',
    };
    (collectTemplateValidationErrors as jest.Mock).mockReturnValue([validationError]);
    const patchTemplate = jest.fn();
    const template = getTemplate('5');
    template.isActive = false;

    render(React.createElement(TemplateControlls, makeProps({ template, patchTemplate })));
    userEvent.click(screen.getByRole('button', { name: new RegExp(formatMsg('template.enable-template')) }));

    expect(dispatch).toHaveBeenCalledWith(setTemplateValidationErrors([validationError]));
    expect(patchTemplate).not.toHaveBeenCalled();
  });
});

describe('TemplateControlls — FIRST STEP DELETE toggle', () => {
  const makeProps = (overrides: Partial<ITemplateControllsProps> = {}) => ({
    template: getTemplate('5'),
    templateStatus: ETemplateStatus.Saved,
    isSubscribed: false,
    cloneTemplate: jest.fn(),
    patchTemplate: jest.fn(),
    deleteTemplate: jest.fn(),
    openRunWorkflowModal: jest.fn(),
    onTemplateDeleted: jest.fn(),
    ...overrides,
  });

  const formatMsg = (id: string) => intlMock.formatMessage({ id });

  it('enables starterCanDelete via patchTemplate when clicking disabled switch', () => {
    const patchTemplate = jest.fn();
    const template = { ...getTemplate('5'), starterCanDelete: false };

    render(React.createElement(TemplateControlls, makeProps({ template, patchTemplate })));

    const switches = screen.getAllByRole('switch');
    const firstStepDeleteSwitch = switches[switches.length - 1];

    expect(firstStepDeleteSwitch).toHaveAttribute('aria-checked', 'false');

    userEvent.click(firstStepDeleteSwitch);

    expect(patchTemplate).toHaveBeenCalledTimes(1);
    expect(patchTemplate).toHaveBeenCalledWith({ changedFields: { starterCanDelete: true } });
  });

  it('disables starterCanDelete via patchTemplate when clicking enabled switch', () => {
    const patchTemplate = jest.fn();
    const template = { ...getTemplate('5'), starterCanDelete: true };

    render(React.createElement(TemplateControlls, makeProps({ template, patchTemplate })));

    const switches = screen.getAllByRole('switch');
    const firstStepDeleteSwitch = switches[switches.length - 1];

    expect(firstStepDeleteSwitch).toHaveAttribute('aria-checked', 'true');

    userEvent.click(firstStepDeleteSwitch);

    expect(patchTemplate).toHaveBeenCalledTimes(1);
    expect(patchTemplate).toHaveBeenCalledWith({ changedFields: { starterCanDelete: false } });
  });

  it('shows explanation tooltip when hovering FIRST STEP DELETE label', async () => {
    render(React.createElement(TemplateControlls, makeProps()));

    userEvent.hover(screen.getByText('templates.first-step-delete'));

    expect(await screen.findByText(formatMsg('templates.first-step-delete-tooltip'))).toBeInTheDocument();
  });
});

describe('TemplateControlls — FIRST STEP DELETE toggle', () => {
  const makeProps = (overrides: Partial<ITemplateControllsProps> = {}) => ({
    template: getTemplate('5'),
    templateStatus: ETemplateStatus.Saved,
    isSubscribed: false,
    cloneTemplate: jest.fn(),
    patchTemplate: jest.fn(),
    deleteTemplate: jest.fn(),
    openRunWorkflowModal: jest.fn(),
    onTemplateDeleted: jest.fn(),
    ...overrides,
  });

  const formatMsg = (id: string) => intlMock.formatMessage({ id });

  it('enables starterCanDelete via patchTemplate when clicking disabled switch', () => {
    const patchTemplate = jest.fn();
    const template = { ...getTemplate('5'), starterCanDelete: false };

    render(React.createElement(TemplateControlls, makeProps({ template, patchTemplate })));

    const switches = screen.getAllByRole('switch');
    const firstStepDeleteSwitch = switches[switches.length - 1];

    expect(firstStepDeleteSwitch).toHaveAttribute('aria-checked', 'false');

    userEvent.click(firstStepDeleteSwitch);

    expect(patchTemplate).toHaveBeenCalledTimes(1);
    expect(patchTemplate).toHaveBeenCalledWith({ changedFields: { starterCanDelete: true } });
  });

  it('disables starterCanDelete via patchTemplate when clicking enabled switch', () => {
    const patchTemplate = jest.fn();
    const template = { ...getTemplate('5'), starterCanDelete: true };

    render(React.createElement(TemplateControlls, makeProps({ template, patchTemplate })));

    const switches = screen.getAllByRole('switch');
    const firstStepDeleteSwitch = switches[switches.length - 1];

    expect(firstStepDeleteSwitch).toHaveAttribute('aria-checked', 'true');

    userEvent.click(firstStepDeleteSwitch);

    expect(patchTemplate).toHaveBeenCalledTimes(1);
    expect(patchTemplate).toHaveBeenCalledWith({ changedFields: { starterCanDelete: false } });
  });

  it('shows explanation tooltip when hovering FIRST STEP DELETE label', async () => {
    render(React.createElement(TemplateControlls, makeProps()));

    userEvent.hover(screen.getByText('templates.first-step-delete'));

    expect(await screen.findByText(formatMsg('templates.first-step-delete-tooltip'))).toBeInTheDocument();
  });
});
