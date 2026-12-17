import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useSelector } from 'react-redux';

import type { ITemplateClient } from '../../../types/template';
import type { TUserListItem } from '../../../types/user';
import {
  getTemplateValidationBatchId,
  getTemplateValidationFocusTarget,
} from '../../../redux/selectors/templateValidation';
import type { ITemplateEditorController } from '../types';
import { KickoffReduxContainer } from '../KickoffRedux';
import { WorkflowTaskFormContainer } from '../TaskForm';
import { GraphTaskEditorPanel, TemplateGraphEditor } from '../TemplateGraphEditor';
import type { TGraphAddTaskIntent } from '../TemplateGraphEditor/types';
import { KICKOFF_NODE_ID } from '../TemplateGraphEditor/utils/templateToGraph';

export interface ITemplateGraphEditorViewProps {
  template: ITemplateClient;
  users: TUserListItem[];
  selectedTaskApiName: string | null;
  controller: ITemplateEditorController;
  selectTask(apiName: string | null): void;
}

export function TemplateGraphEditorView({
  template,
  users,
  selectedTaskApiName,
  controller,
  selectTask,
}: ITemplateGraphEditorViewProps) {
  const validationFocusTarget = useSelector(getTemplateValidationFocusTarget);
  const validationBatchId = useSelector(getTemplateValidationBatchId);
  const handledValidationBatchIdRef = useRef<number | null>(null);
  const [isOpenedByValidation, setIsOpenedByValidation] = useState(false);

  const selectedTask = useMemo(
    () => controller.sortedTasks.find((task) => task.apiName === selectedTaskApiName) ?? null,
    [controller.sortedTasks, selectedTaskApiName],
  );
  const isEditorOpen = selectedTaskApiName !== null;

  useEffect(() => {
    if (!validationFocusTarget || handledValidationBatchIdRef.current === validationBatchId) return;

    handledValidationBatchIdRef.current = validationBatchId;

    if (validationFocusTarget.taskUuid === null) {
      setIsOpenedByValidation(false);
      selectTask(KICKOFF_NODE_ID);
      return;
    }

    const targetTask = controller.sortedTasks.find((task) => task.uuid === validationFocusTarget.taskUuid);
    if (!targetTask) return;

    setIsOpenedByValidation(true);
    selectTask(targetTask.apiName);
  }, [controller.sortedTasks, selectTask, validationBatchId, validationFocusTarget]);

  const handleTaskEdit = useCallback(
    (taskApiName: string): void => {
      setIsOpenedByValidation(false);
      selectTask(taskApiName);
    },
    [selectTask],
  );

  const handleTaskDelete = useCallback(
    (taskApiName: string): void => {
      const task = controller.sortedTasks.find(({ apiName }) => apiName === taskApiName);
      if (task) controller.removeTask(task);
    },
    [controller],
  );

  const handleKickoffEdit = useCallback((): void => {
    setIsOpenedByValidation(false);
    selectTask(KICKOFF_NODE_ID);
  }, [selectTask]);

  const handleClose = useCallback((): void => {
    setIsOpenedByValidation(false);
    selectTask(null);
  }, [selectTask]);

  const handleAddTask = useCallback(
    (intent: TGraphAddTaskIntent): void => {
      const createdApiName = controller.addTaskFromGraph(intent);
      if (createdApiName) {
        setIsOpenedByValidation(false);
        selectTask(createdApiName);
      }
    },
    [controller, selectTask],
  );

  return (
    <>
      <TemplateGraphEditor
        template={template}
        onTaskEdit={handleTaskEdit}
        onTaskDelete={handleTaskDelete}
        onKickoffEdit={handleKickoffEdit}
        onAddTask={handleAddTask}
      />
      {isEditorOpen && (
        <GraphTaskEditorPanel onClose={handleClose}>
          {selectedTaskApiName === KICKOFF_NODE_ID ? (
            <KickoffReduxContainer
              setKickoff={controller.setKickoff}
              forceOpen
              embedded
              onOpenChange={(isOpen: boolean) => {
                if (!isOpen) handleClose();
              }}
            />
          ) : (
            selectedTask && (
              <WorkflowTaskFormContainer
                key={selectedTask.uuid}
                task={selectedTask}
                users={users}
                scrollTarget={null}
                isOpenedByValidation={isOpenedByValidation}
                embedded
              />
            )
          )}
        </GraphTaskEditorPanel>
      )}
    </>
  );
}
