import React from 'react';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useSelector } from 'react-redux';

import { GRAPH_SHOWCASE_TEMPLATE } from '../../TemplateGraphEditor/fixtures/graphShowcaseTemplate';
import { KICKOFF_NODE_ID } from '../../TemplateGraphEditor/utils/templateToGraph';
import {
  getTemplateValidationBatchId,
  getTemplateValidationErrors,
  getTemplateValidationFocusTarget,
} from '../../../../redux/selectors/templateValidation';
import { WorkflowTaskFormContainer } from '../../TaskForm';
import type { ITemplateEditorController } from '../../types';
import { TemplateGraphEditorView } from '../TemplateGraphEditorView';

jest.mock('../../TemplateGraphEditor', () => ({
  TemplateGraphEditor: ({
    onTaskDelete,
    onTaskEdit,
  }: {
    onTaskDelete(apiName: string): void;
    onTaskEdit(apiName: string): void;
  }) => (
    <>
      <button type="button" onClick={() => onTaskDelete('task-linear')}>
        Delete graph task
      </button>
      <button type="button" onClick={() => onTaskEdit('task-linear')}>
        Edit graph task
      </button>
    </>
  ),
  GraphTaskEditorPanel: ({ children, onClose }: { children: React.ReactNode; onClose(): void }) => (
    <div>
      <button type="button" onClick={onClose}>
        Close panel
      </button>
      {children}
    </div>
  ),
}));

jest.mock('../../KickoffRedux', () => ({
  KickoffReduxContainer: () => null,
}));

jest.mock('../../TaskForm', () => ({
  WorkflowTaskFormContainer: jest.fn(() => null),
}));

const createController = (): ITemplateEditorController => ({
  sortedTasks: GRAPH_SHOWCASE_TEMPLATE.tasks,
  openedTasks: {},
  openedDelays: {},
  setKickoff: jest.fn(),
  addTask: jest.fn(),
  addTaskBefore: jest.fn(),
  addTaskFromGraph: jest.fn(),
  removeTask: jest.fn(),
  cloneTask: jest.fn(),
  moveTask: jest.fn(),
  addDelay: jest.fn(),
  editDelay: jest.fn(),
  deleteDelay: jest.fn(),
  toggleTask: jest.fn(),
  toggleDelay: jest.fn(),
});

describe('TemplateGraphEditorView', () => {
  beforeEach(() => {
    jest.clearAllMocks();
    (useSelector as jest.Mock).mockImplementation((selector: (state: unknown) => unknown) =>
      selector({
        templateValidation: {
          errors: [],
          batchId: 0,
          focusTarget: null,
        },
      }),
    );
  });

  it('should remove the graph task resolved by apiName', () => {
    const controller = createController();

    render(
      <TemplateGraphEditorView
        template={GRAPH_SHOWCASE_TEMPLATE}
        users={[]}
        selectedTaskApiName={null}
        controller={controller}
        selectTask={jest.fn()}
      />,
    );

    userEvent.click(screen.getByRole('button', { name: 'Delete graph task' }));

    expect(controller.removeTask).toHaveBeenCalledWith(expect.objectContaining({ apiName: 'task-linear' }));
  });

  it('should ignore an unknown graph task apiName', () => {
    const controller = createController();
    controller.sortedTasks = [];

    render(
      <TemplateGraphEditorView
        template={GRAPH_SHOWCASE_TEMPLATE}
        users={[]}
        selectedTaskApiName={null}
        controller={controller}
        selectTask={jest.fn()}
      />,
    );

    userEvent.click(screen.getByRole('button', { name: 'Delete graph task' }));

    expect(controller.removeTask).not.toHaveBeenCalled();
  });

  it('should open the target task panel with isOpenedByValidation, reset on manual edit, and re-open on a new batch', () => {
    const controller = createController();
    const targetTask = controller.sortedTasks[0];
    const selectTask = jest.fn();
    const target = { taskUuid: targetTask.uuid, section: null, elementApiName: targetTask.apiName };
    const error = {
      apiName: targetTask.apiName,
      message: 'validation.task-performers-empty',
      target,
      entitySnapshot: '{}',
    };
    const mockBatch = (batchId: number, focusTarget: typeof target | null) => {
      (useSelector as jest.Mock).mockImplementation((selector: unknown) => {
        if (selector === getTemplateValidationErrors) return [error];
        if (selector === getTemplateValidationBatchId) return batchId;
        if (selector === getTemplateValidationFocusTarget) return focusTarget;
        return undefined;
      });
    };

    mockBatch(1, target);
    const { rerender } = render(
      <TemplateGraphEditorView
        template={GRAPH_SHOWCASE_TEMPLATE}
        users={[]}
        selectedTaskApiName={null}
        controller={controller}
        selectTask={selectTask}
      />,
    );

    expect(selectTask).toHaveBeenCalledWith(targetTask.apiName);

    rerender(
      <TemplateGraphEditorView
        template={GRAPH_SHOWCASE_TEMPLATE}
        users={[]}
        selectedTaskApiName={targetTask.apiName}
        controller={controller}
        selectTask={selectTask}
      />,
    );
    const formMock = WorkflowTaskFormContainer as unknown as jest.Mock;
    expect(formMock.mock.calls[formMock.mock.calls.length - 1][0]).toMatchObject({
      task: targetTask,
      isOpenedByValidation: true,
    });

    userEvent.click(screen.getByRole('button', { name: 'Close panel' }));
    expect(selectTask).toHaveBeenLastCalledWith(null);

    rerender(
      <TemplateGraphEditorView
        template={GRAPH_SHOWCASE_TEMPLATE}
        users={[]}
        selectedTaskApiName={null}
        controller={controller}
        selectTask={selectTask}
      />,
    );
    userEvent.click(screen.getByRole('button', { name: 'Edit graph task' }));
    rerender(
      <TemplateGraphEditorView
        template={GRAPH_SHOWCASE_TEMPLATE}
        users={[]}
        selectedTaskApiName={targetTask.apiName}
        controller={controller}
        selectTask={selectTask}
      />,
    );
    expect(formMock.mock.calls[formMock.mock.calls.length - 1][0]).toMatchObject({
      isOpenedByValidation: false,
    });

    selectTask.mockClear();
    mockBatch(2, target);
    rerender(
      <TemplateGraphEditorView
        template={GRAPH_SHOWCASE_TEMPLATE}
        users={[]}
        selectedTaskApiName={null}
        controller={controller}
        selectTask={selectTask}
      />,
    );
    expect(selectTask).toHaveBeenCalledWith(targetTask.apiName);
  });

  it('should not open the side panel when existing errors already have focusTarget cleared', () => {
    const controller = createController();
    const targetTask = controller.sortedTasks[0];
    const selectTask = jest.fn();

    (useSelector as jest.Mock).mockImplementation((selector: unknown) => {
      if (selector === getTemplateValidationErrors) {
        return [
          {
            apiName: targetTask.apiName,
            message: 'validation.task-performers-empty',
            target: { taskUuid: targetTask.uuid, section: null, elementApiName: targetTask.apiName },
            entitySnapshot: '{}',
          },
        ];
      }
      if (selector === getTemplateValidationBatchId) return 1;
      if (selector === getTemplateValidationFocusTarget) return null;
      return undefined;
    });

    render(
      <TemplateGraphEditorView
        template={GRAPH_SHOWCASE_TEMPLATE}
        users={[]}
        selectedTaskApiName={null}
        controller={controller}
        selectTask={selectTask}
      />,
    );

    expect(selectTask).not.toHaveBeenCalled();
  });

  it('should open the kickoff panel when a kickoff validation error arrives', () => {
    const controller = createController();
    const selectTask = jest.fn();
    const target = { taskUuid: null, section: null, elementApiName: 'kickoff-field-1' };

    (useSelector as jest.Mock).mockImplementation((selector: unknown) => {
      if (selector === getTemplateValidationErrors) {
        return [
          {
            apiName: 'kickoff-field-1',
            message: 'validation.kickoff-field-empty',
            target,
            entitySnapshot: '{}',
          },
        ];
      }
      if (selector === getTemplateValidationBatchId) return 1;
      if (selector === getTemplateValidationFocusTarget) return target;
      return undefined;
    });

    render(
      <TemplateGraphEditorView
        template={GRAPH_SHOWCASE_TEMPLATE}
        users={[]}
        selectedTaskApiName={null}
        controller={controller}
        selectTask={selectTask}
      />,
    );

    expect(selectTask).toHaveBeenCalledWith(KICKOFF_NODE_ID);
  });
});
