import React from 'react';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useDispatch, useSelector } from 'react-redux';

import type { ITemplateTaskClient } from '../../../../types/template';
import { makeFieldsetBindingClient } from '../../../../__stubs__/fieldsets.factory';
import { makeTemplateTaskClient } from '../../../../__stubs__/templates.factory';
import { clearTemplateValidationFocus } from '../../../../redux/templateValidation/slice';
import { ETaskFormParts } from '../../types';

jest.mock('react', () => {
  const actual = jest.requireActual('react');
  return { ...actual, default: actual, __esModule: true };
});

jest.mock('../../../../redux/selectors/template', () => ({
  getKickoff: jest.fn(),
  getTemplateTasks: jest.fn(),
  getTemplateData: jest.fn(),
}));

jest.mock('../../TaskForm/utils/getTaskVariables', () => ({
  getVariables: jest.fn(() => []),
}));

jest.mock('../../FieldsetOutputsPreview/FieldsetOutputsPreview', () => ({
  FieldsetOutputsPreview: (props: { fieldsets: Array<{ apiNameBinding: string }>; onGroupClick?: () => void }) =>
    React.createElement(
      'div',
      null,
      props.fieldsets.map((fieldset) =>
        React.createElement(
          'button',
          {
            key: fieldset.apiNameBinding,
            type: 'button',
            onClick: props.onGroupClick,
          },
          fieldset.apiNameBinding,
        ),
      ),
    ),
}));

jest.mock('../../ExtraFields/utils/ExtraFieldsLabels', () => ({
  ExtraFieldsLabels: () => null,
}));
jest.mock('../TaskItemUsers', () => ({
  TaskItemUsers: () => null,
}));
jest.mock('../../../RichText', () => ({
  RichText: () => null,
}));
jest.mock('../../TaskRenderDueInInfo', () => ({
  TaskRenderDueIn: jest.fn(() => null),
}));
jest.mock('../../TaskRenderConditionsInfo', () => ({
  TaskRenderConditionsInfo: jest.fn(() => null),
}));
jest.mock('../../TaskRenderReturnInfo', () => ({
  TaskRenderReturnInfo: jest.fn(() => null),
}));

import { TaskItem } from '../TaskItem';
import { getKickoff, getTemplateTasks, getTemplateData } from '../../../../redux/selectors/template';

describe('TaskItem', () => {
  const makeTask = (overrides: Partial<ITemplateTaskClient> = {}) =>
    makeTemplateTaskClient({
      name: 'Task 1',
      fieldsets: [makeFieldsetBindingClient({ apiNameBinding: 'fs-1' })],
      ...overrides,
    });

  beforeEach(() => {
    jest.clearAllMocks();
    (useDispatch as jest.Mock).mockReturnValue(jest.fn());
    (useSelector as jest.Mock).mockImplementation((selector: (state: unknown) => unknown) =>
      selector({
        templateValidation: {
          errors: [],
          batchId: 0,
          focusTarget: null,
        },
      }),
    );
    (getKickoff as jest.Mock).mockReturnValue({ fields: [], fieldsets: [] });
    (getTemplateTasks as jest.Mock).mockReturnValue([]);
    (getTemplateData as jest.Mock).mockReturnValue({ id: 1 });
  });

  describe('click on fieldset preview', () => {
    it('sets scrollTarget to Fields (not Fieldsets) and opens the task form', () => {
      const setScrollTarget = jest.fn();
      const toggleIsOpenTask = jest.fn();

      render(
        React.createElement(TaskItem, {
          task: makeTask(),
          setScrollTarget,
          toggleIsOpenTask,
        }),
      );

      userEvent.click(screen.getByRole('button', { name: 'fs-1' }));

      expect(setScrollTarget).toHaveBeenCalledTimes(1);
      expect(setScrollTarget).toHaveBeenCalledWith(ETaskFormParts.Fields);
      expect(toggleIsOpenTask).toHaveBeenCalledTimes(1);
    });
  });

  describe('task-level validation error', () => {
    const originalScrollIntoView = window.HTMLElement.prototype.scrollIntoView;

    afterEach(() => {
      window.HTMLElement.prototype.scrollIntoView = originalScrollIntoView;
    });

    it('renders the error without scrolling or clearing validation focus', () => {
      const dispatch = jest.fn();
      const scrollIntoView = jest.fn();
      const task = makeTask({ apiName: 'task-1', uuid: 'task-uuid-1' });
      window.HTMLElement.prototype.scrollIntoView = scrollIntoView;
      (useDispatch as jest.Mock).mockReturnValue(dispatch);
      (useSelector as jest.Mock).mockImplementation((selector: (state: unknown) => unknown) =>
        selector({
          templateValidation: {
            errors: [
              {
                apiName: 'task-1',
                message: 'Task name is required',
                target: { taskUuid: 'task-uuid-1', section: null, elementApiName: 'task-1' },
                entitySnapshot: '{}',
              },
            ],
            batchId: 1,
            focusTarget: { taskUuid: 'task-uuid-1', section: null, elementApiName: 'task-1' },
          },
        }),
      );

      render(
        React.createElement(TaskItem, {
          task,
          setScrollTarget: jest.fn(),
          toggleIsOpenTask: jest.fn(),
        }),
      );

      expect(screen.getByRole('alert')).toHaveTextContent('Task name is required');
      expect(scrollIntoView).not.toHaveBeenCalled();
      expect(dispatch).not.toHaveBeenCalledWith(clearTemplateValidationFocus());
    });
  });
});
