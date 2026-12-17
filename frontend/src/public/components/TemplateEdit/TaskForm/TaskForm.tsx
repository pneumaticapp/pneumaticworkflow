import React, { useCallback, useEffect, useLayoutEffect, useMemo, useRef } from 'react';
import { useIntl } from 'react-intl';
import { useSelector } from 'react-redux';
import classnames from 'classnames';

import { TaskDescriptionEditor } from './TaskDescriptionEditor';
import { scrollToElement } from '../../../utils/helpers';
import type { TUserListItem } from '../../../types/user';
import type { ITemplateKickoffClient, ITemplateTaskClient, TTaskVariable } from '../../../types/template';
import { EStartingType } from '../../../types/template';
import type { TTaskFormPart } from '../types';
import { ETaskFormParts } from '../types';
import { OutputFormIntl } from '../OutputForm/OutputForm';
import { ShowMore } from '../../UI/ShowMore';
import { TaskPerformers } from './TaskPerformers';
import { CheckIfConditions, removeDeletedTasks, StartAfterCondition } from './Conditions';
import type { ICondition } from '../../../types/templateTaskConditions';
import { InputWithVariables } from '../InputWithVariables';
import type { TPatchTaskPayload } from '../../../redux/actions';

import { ReturnTo } from './ReturnTo';
import { DueDate } from './DueDate';
import { getFieldsetsCatalogIsLoading } from '../../../redux/selectors/fieldsets';
import { getSingleLineVariables, getSystemVariables, getTaskVariables, getVariables } from './utils/getTaskVariables';

import { TemplateValidationError, useValidationErrorSections } from '../TemplateValidationError';
import styles from '../TemplateEdit.css';

import { TaskItemUsers } from '../TaskItem/TaskItemUsers';
import { TaskRenderDueIn } from '../TaskRenderDueInInfo';
import { TaskRenderConditionsInfo } from '../TaskRenderConditionsInfo';
import { TaskRenderExtraFieldsInfo } from '../TaskRenderExtraFieldsInfo';
import { TaskRenderReturnInfo } from '../TaskRenderReturnInfo';
import { StepName } from '../../StepName';

export interface ITaskFormProps {
  task: ITemplateTaskClient;
  users: TUserListItem[];
  isSubscribed: boolean;
  scrollTarget: TTaskFormPart;
  isOpenedByValidation?: boolean;
  accountId: number;
  isTeamInvitesModalOpen: boolean;
  tasks: ITemplateTaskClient[];
  kickoff: ITemplateKickoffClient;
  patchTask(args: TPatchTaskPayload): void;
  embedded?: boolean;
}

export function TaskForm({
  task,
  users,
  isSubscribed,
  accountId,
  scrollTarget,
  isOpenedByValidation,
  isTeamInvitesModalOpen,
  tasks,
  kickoff,
  patchTask,
  templateId,
  embedded = false,
}: ITaskFormProps & { templateId: number | undefined }) {
  if (!task) return null;
  const { formatMessage } = useIntl();
  const fieldsetsCatalogLoading = useSelector(getFieldsetsCatalogIsLoading);
  const wrapperRef = useRef<HTMLDivElement>(null);
  const taskName = task.name || '';
  const listVariables = useMemo(
    () => getTaskVariables(kickoff, tasks, task, templateId),
    [kickoff, task, tasks, templateId],
  );
  const templateVariables = useMemo(() => getVariables({ kickoff, tasks, templateId }), [kickoff, tasks, templateId]);
  const listSystemVariables = useMemo(() => [...getSystemVariables(), ...listVariables], [listVariables]);
  const taskFormPartsRefs = {
    [ETaskFormParts.AssignPerformers]: useRef<HTMLDivElement>(null),
    [ETaskFormParts.DueIn]: useRef<HTMLDivElement>(null),
    [ETaskFormParts.Fields]: useRef<HTMLDivElement>(null),
    [ETaskFormParts.Fieldsets]: useRef<HTMLDivElement>(null),
    [ETaskFormParts.StartsAfter]: useRef<HTMLDivElement>(null),
    [ETaskFormParts.CheckIf]: useRef<HTMLDivElement>(null),
    [ETaskFormParts.ReturnTo]: useRef<HTMLDivElement>(null),
  };
  const startingOrder: TTaskVariable[] = [
    {
      title: formatMessage({ id: 'templates.conditions.starting-order.kick-off' }),
      apiName: `kick-off`,
      type: EStartingType.Kickoff,
    },
    ...tasks
      .filter((localTask) => task.apiName !== localTask.apiName)
      .map((currentTask) => {
        return {
          apiName: currentTask.apiName,
          title: currentTask.name,
          type: EStartingType.Task,
          richSubtitle: <StepName initialStepName={currentTask.name} templateId={templateId || 0} />,
        };
      }),
  ];

  const onEdit = useCallback(
    (conditions: ICondition[]) => {
      patchTask({ taskUUID: task.uuid, changedFields: { conditions } });
    },
    [patchTask, task.uuid],
  );

  useEffect(() => {
    removeDeletedTasks(startingOrder, task.conditions, onEdit);
  }, [startingOrder, task.conditions, onEdit]);

  const { errorSections, getSectionBatchId } = useValidationErrorSections(task.uuid);

  useLayoutEffect(() => {
    if (isOpenedByValidation) return;

    const scrollKey = scrollTarget === ETaskFormParts.Fieldsets ? ETaskFormParts.Fields : scrollTarget;
    const scrollTo = (scrollKey && taskFormPartsRefs[scrollKey]?.current) || wrapperRef.current;

    if (scrollTo) scrollToElement(scrollTo);
  }, []);

  const setCurrentTask = (changedFields: Partial<ITemplateTaskClient>) => {
    patchTask({ taskUUID: task.uuid, changedFields });
  };

  const handleTaskFieldChange =
    (field: keyof ITemplateTaskClient) => (value: ITemplateTaskClient[keyof ITemplateTaskClient]) => {
      setCurrentTask({ [field]: value });
    };

  const createWidget = useCallback(
    (Component, props) => {
      return (toggle: () => void) => (
        <Component
          task={props.task}
          onClick={toggle}
          isInTaskForm={props.isInTaskForm}
          isStartTask={props.isStartTask}
        />
      );
    },
    [task],
  );

  const taskFormParts = [
    {
      formPartId: ETaskFormParts.AssignPerformers,
      title: 'tasks.task-assign-help',
      component: (
        <>
          <TaskPerformers
            users={users}
            task={task}
            tasks={tasks}
            variables={listVariables}
            setCurrentTask={setCurrentTask}
            isTeamInvitesModalOpen={isTeamInvitesModalOpen}
          />
          <TemplateValidationError apiNames={[task.apiName]} section={ETaskFormParts.AssignPerformers} />
        </>
      ),
      widget: createWidget(TaskItemUsers, { task }),
    },
    {
      formPartId: ETaskFormParts.DueIn,
      title: 'tasks.task-due-date',
      component: (
        <div className={styles['task-fields-wrapper']}>
          <DueDate
            dueDate={task.rawDueDate}
            onChange={handleTaskFieldChange('rawDueDate')}
            currentTask={task}
            kickoff={kickoff}
            tasks={tasks}
          />
        </div>
      ),
      widget: createWidget(TaskRenderDueIn, { task, isInTaskForm: true }),
    },
    {
      formPartId: ETaskFormParts.Fields,
      title: 'tasks.task-outputs-create-help',
      component: (
        <OutputFormIntl
          mode="taskMerged"
          task={task}
          fieldsetsCatalogLoading={fieldsetsCatalogLoading}
          accountId={accountId}
          show={ETaskFormParts.Fields === scrollTarget || ETaskFormParts.Fieldsets === scrollTarget}
          patchTask={patchTask}
        />
      ),
      widget: createWidget(TaskRenderExtraFieldsInfo, { task }),
    },
    {
      formPartId: ETaskFormParts.StartsAfter,
      title: 'templates.starts-after.title',
      component: (
        <StartAfterCondition
          isSubscribed={isSubscribed}
          conditions={task.conditions}
          startingOrder={startingOrder}
          variables={listVariables}
          users={users}
          onEdit={handleTaskFieldChange('conditions')}
        />
      ),
      widget: createWidget(TaskRenderConditionsInfo, {
        task,
        isInTaskForm: true,
        isStartTask: true,
      }),
    },
    {
      formPartId: ETaskFormParts.CheckIf,
      title: 'templates.conditions.check-if-title',
      component: (
        <CheckIfConditions
          isSubscribed={isSubscribed}
          conditions={task.conditions}
          startingOrder={startingOrder}
          variables={listVariables}
          users={users}
          onEdit={handleTaskFieldChange('conditions')}
        />
      ),
      widget: createWidget(TaskRenderConditionsInfo, { task, isInTaskForm: true, isStartTask: false }),
    },
    {
      formPartId: ETaskFormParts.ReturnTo,
      title: 'templates.return-to.title',
      component: (
        <ReturnTo
          variables={listVariables}
          tasks={tasks}
          currentTaskRevertTask={task.revertTask}
          setCurrentTask={setCurrentTask}
          taskAncestors={new Set(task.ancestors)}
        />
      ),
      widget: createWidget(TaskRenderReturnInfo, { task }),
    },
  ];

  return (
    <div ref={wrapperRef} className={classnames(styles['task_form'], embedded && styles['task_form--embedded'])}>
      <div className={styles['task_form-popover']}>
        <div className={styles['task-fields-wrapper']}>
          <InputWithVariables
            placeholder={formatMessage({ id: 'tasks.task-task-name-placeholder' })}
            listVariables={getSingleLineVariables(listSystemVariables)}
            templateVariables={templateVariables}
            showInsertButton
            value={taskName}
            onChange={(value: string) => {
              handleTaskFieldChange('name')(value);

              return Promise.resolve(value);
            }}
            className={styles['task-name-field']}
            toolipText={formatMessage({ id: 'tasks.task-description-button-tooltip' })}
          />
          <TemplateValidationError apiNames={[task.apiName]} section={null} />
          <TaskDescriptionEditor
            handleChange={(value: string) => {
              handleTaskFieldChange('description')(value);

              return Promise.resolve(value);
            }}
            handleChangeChecklists={handleTaskFieldChange('checklists')}
            value={task.description || ''}
            listVariables={listSystemVariables}
            templateVariables={templateVariables}
            accountId={accountId}
          />
          <TemplateValidationError
            apiNames={(task.checklists || []).flatMap((checklist) => [
              checklist.apiName,
              ...(checklist.selections || []).map((selection) => selection.apiName),
            ])}
          />
        </div>

        {taskFormParts.map(({ title, component, formPartId, widget }) => (
          <ShowMore
            isDisabled={title === 'templates.return-to.title' && tasks.length < 2}
            label={formatMessage({ id: title })}
            containerClassName={styles['task-accordion-container']}
            isInitiallyVisible={embedded || formPartId === scrollTarget || errorSections.includes(formPartId)}
            key={`${title}-${getSectionBatchId(formPartId)}`}
            innerRef={taskFormPartsRefs[formPartId]}
            widget={widget}
            isFromTaskForm
          >
            {component}
          </ShowMore>
        ))}
      </div>
    </div>
  );
}
