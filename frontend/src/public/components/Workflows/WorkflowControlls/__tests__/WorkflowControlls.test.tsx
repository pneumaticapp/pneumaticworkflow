// <reference types="jest" />
import React from 'react';
import { render, screen } from '@testing-library/react';
import { useDispatch, useSelector } from 'react-redux';

import { TDropdownMenuOption } from '../../../UI';
import { enMessages } from '../../../../lang/locales/en_US';
import { EWorkflowStatus, IWorkflowClient } from '../../../../types/workflow';
import { getCanChangeWorkflow } from '../../../../redux/selectors/permissions';
import { getAuthUserId } from '../../../../redux/selectors/authUser';

import { WorkflowControllsComponents } from '../WorkflowControlls';

jest.mock('../../utils/getSnoozeOptions', () => ({
  getSnoozeOptions: () => [],
}));

jest.mock('../../../../redux/selectors/permissions', () => ({
  getCanChangeWorkflow: jest.fn(),
}));

jest.mock('../../../../redux/selectors/authUser', () => ({
  getAuthUserId: jest.fn(),
}));

type TResumeCase = {
  name: string;
  status: EWorkflowStatus;
  isHidden: boolean;
};

describe('WorkflowControllsComponents', () => {
  const RESUME_LABEL = enMessages['workflows.card-resume'];
  const createWorkflow = (status: EWorkflowStatus) => {
    const workflow: Partial<IWorkflowClient> = {
      id: 1,
      status,
      isUrgent: false,
      finalizable: true,
      template: null,
      completedTasks: [],
    };

    return workflow as IWorkflowClient;
  };

  const renderResumeOption = (status: EWorkflowStatus) => {
    render(
      <WorkflowControllsComponents workflow={createWorkflow(status)} timezone="UTC">
        {(options: TDropdownMenuOption[]) => {
          const option = options.find(({ label }) => label === RESUME_LABEL);

          expect(option).toBeDefined();

          return <span aria-label={RESUME_LABEL} data-hidden={String(Boolean(option?.isHidden))} />;
        }}
      </WorkflowControllsComponents>,
    );
  };

  beforeEach(() => {
    (useDispatch as jest.Mock).mockReturnValue(jest.fn());
    (getCanChangeWorkflow as jest.Mock).mockReturnValue(() => true);
    (getAuthUserId as jest.Mock).mockReturnValue(1);
    (useSelector as jest.Mock).mockImplementation((selector: (state: Record<string, never>) => unknown) =>
      selector({}),
    );
  });

  const cases: TResumeCase[] = [
    {
      name: 'finished',
      status: EWorkflowStatus.Finished,
      isHidden: false,
    },
    {
      name: 'snoozed',
      status: EWorkflowStatus.Snoozed,
      isHidden: false,
    },
    {
      name: 'running',
      status: EWorkflowStatus.Running,
      isHidden: true,
    },
  ];

  it.each(cases)('sets resume hidden=$isHidden for $name workflow', ({ status, isHidden }: TResumeCase) => {
    renderResumeOption(status);

    expect(screen.getByLabelText(RESUME_LABEL)).toHaveAttribute('data-hidden', String(isHidden));
  });

  it('renders no options while the permissions answer for the workflow has not arrived', () => {
    (getCanChangeWorkflow as jest.Mock).mockReturnValueOnce(() => false);

    const renderChildren = jest.fn(() => null);

    render(
      <WorkflowControllsComponents workflow={createWorkflow(EWorkflowStatus.Snoozed)} timezone="UTC">
        {renderChildren}
      </WorkflowControllsComponents>,
    );

    expect(renderChildren).toHaveBeenCalledWith([]);
  });
});

describe('WorkflowControllsComponents — starter delete permissions', () => {
  const DELETE_LABEL = enMessages['workflows.card-delete'];
  const mockState = {};

  const makeStarterWorkflow = (overrides: Partial<IWorkflowClient> = {}): IWorkflowClient =>
    ({
      id: 1,
      status: EWorkflowStatus.Running,
      isUrgent: false,
      finalizable: true,
      starterCanDelete: true,
      workflowStarter: 10,
      template: null,
      completedTasks: [],
      ...overrides,
    }) as IWorkflowClient;

  beforeEach(() => {
    (useDispatch as jest.Mock).mockReturnValue(jest.fn());
    (getCanChangeWorkflow as jest.Mock).mockReturnValue(() => false);
    (getAuthUserId as jest.Mock).mockReturnValue(10);
    (useSelector as jest.Mock).mockImplementation((selector: (state: typeof mockState) => unknown) =>
      selector(mockState),
    );
  });

  it('shows only Delete without upperline for starter when starterCanDelete is enabled and no tasks are completed', () => {
    const renderChildren = jest.fn(() => null);

    render(
      <WorkflowControllsComponents workflow={makeStarterWorkflow()} timezone="UTC">
        {renderChildren}
      </WorkflowControllsComponents>,
    );

    expect(renderChildren).toHaveBeenCalledTimes(1);
    expect(renderChildren).toHaveBeenCalledWith([
      expect.objectContaining({
        label: DELETE_LABEL,
        withUpperline: false,
        isHidden: false,
      }),
    ]);
  });

  it('hides menu for starter when workflow already has a completed task', () => {
    const renderChildren = jest.fn(() => null);
    const workflow = makeStarterWorkflow({
      completedTasks: [{ id: 101, name: 'Step 1', number: 1 }] as IWorkflowClient['completedTasks'],
    });

    render(
      <WorkflowControllsComponents workflow={workflow} timezone="UTC">
        {renderChildren}
      </WorkflowControllsComponents>,
    );

    expect(renderChildren).toHaveBeenCalledTimes(1);
    expect(renderChildren).toHaveBeenCalledWith([]);
  });

  it('hides menu for starter when starterCanDelete is false', () => {
    const renderChildren = jest.fn(() => null);

    render(
      <WorkflowControllsComponents workflow={makeStarterWorkflow({ starterCanDelete: false })} timezone="UTC">
        {renderChildren}
      </WorkflowControllsComponents>,
    );

    expect(renderChildren).toHaveBeenCalledTimes(1);
    expect(renderChildren).toHaveBeenCalledWith([]);
  });

  it('hides menu for non-owner user when workflow was started by another user', () => {
    const renderChildren = jest.fn(() => null);

    render(
      <WorkflowControllsComponents workflow={makeStarterWorkflow({ workflowStarter: 999 })} timezone="UTC">
        {renderChildren}
      </WorkflowControllsComponents>,
    );

    expect(renderChildren).toHaveBeenCalledTimes(1);
    expect(renderChildren).toHaveBeenCalledWith([]);
  });

  it('hides menu for non-owner user when workflowStarter is null', () => {
    const renderChildren = jest.fn(() => null);

    render(
      <WorkflowControllsComponents workflow={makeStarterWorkflow({ workflowStarter: null })} timezone="UTC">
        {renderChildren}
      </WorkflowControllsComponents>,
    );

    expect(renderChildren).toHaveBeenCalledTimes(1);
    expect(renderChildren).toHaveBeenCalledWith([]);
  });

  it('returns empty options for starter when workflow status is Aborted', () => {
    const renderChildren = jest.fn(() => null);

    render(
      <WorkflowControllsComponents workflow={makeStarterWorkflow({ status: EWorkflowStatus.Aborted })} timezone="UTC">
        {renderChildren}
      </WorkflowControllsComponents>,
    );

    expect(renderChildren).toHaveBeenCalledTimes(1);
    expect(renderChildren).toHaveBeenCalledWith([]);
  });

  it('shows full options list and upperline on Delete for owner even when starterCanDelete is false', () => {
    (getCanChangeWorkflow as jest.Mock).mockReturnValueOnce(() => true);
    const renderChildren = jest.fn(() => null);

    render(
      <WorkflowControllsComponents workflow={makeStarterWorkflow({ starterCanDelete: false })} timezone="UTC">
        {renderChildren}
      </WorkflowControllsComponents>,
    );

    expect(renderChildren).toHaveBeenCalledTimes(1);
    expect(renderChildren).toHaveBeenCalledWith(
      expect.arrayContaining([
        expect.objectContaining({
          label: enMessages['workflows.card-resume'],
        }),
        expect.objectContaining({
          label: DELETE_LABEL,
          withUpperline: true,
        }),
      ]),
    );
  });
});
