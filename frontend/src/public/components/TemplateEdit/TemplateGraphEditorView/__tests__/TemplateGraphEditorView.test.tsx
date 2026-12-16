import React from 'react';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useSelector } from 'react-redux';

import { GRAPH_SHOWCASE_TEMPLATE } from '../../TemplateGraphEditor/fixtures/graphShowcaseTemplate';
import { KICKOFF_NODE_ID } from '../../TemplateGraphEditor/utils/templateToGraph';
import {
  getTemplateValidationBatchId,
  getTemplateValidationErrors,
} from '../../../../redux/selectors/templateValidation';
import type { ITemplateEditorController } from '../../types';
import { TemplateGraphEditorView } from '../TemplateGraphEditorView';

jest.mock('../../TemplateGraphEditor', () => ({
  TemplateGraphEditor: ({ onTaskDelete }: { onTaskDelete(apiName: string): void }) => (
    <button type="button" onClick={() => onTaskDelete('task-linear')}>
      Delete graph task
    </button>
  ),
  GraphTaskEditorPanel: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
}));

jest.mock('../../KickoffRedux', () => ({
  KickoffReduxContainer: () => null,
}));

jest.mock('../../TaskForm', () => ({
  WorkflowTaskFormContainer: () => null,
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
    (useSelector as jest.Mock).mockImplementation((selector: (state: unknown) => unknown) =>
      selector({
        templateValidation: {
          errors: [],
          batchId: 0,
          focusApiName: null,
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

  it('should open the target task panel when a task validation error arrives', () => {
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

    expect(selectTask).toHaveBeenCalledWith(targetTask.apiName);
  });

  it('should open the kickoff panel when a kickoff validation error arrives', () => {
    const controller = createController();
    const selectTask = jest.fn();

    (useSelector as jest.Mock).mockImplementation((selector: unknown) => {
      if (selector === getTemplateValidationErrors) {
        return [
          {
            apiName: 'kickoff-field-1',
            message: 'validation.kickoff-field-empty',
            target: { taskUuid: null, section: null, elementApiName: 'kickoff-field-1' },
            entitySnapshot: '{}',
          },
        ];
      }
      if (selector === getTemplateValidationBatchId) return 1;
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
