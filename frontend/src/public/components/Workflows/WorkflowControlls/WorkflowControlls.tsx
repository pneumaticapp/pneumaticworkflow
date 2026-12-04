import React from 'react';
import { useDispatch, useSelector } from 'react-redux';
import { useIntl } from 'react-intl';
import Switch from 'rc-switch';
import classnames from 'classnames';

import type { TDropdownMenuOption } from '../../UI/DropdownMenu/types';
import {
  UnionIcon,
  PencilIcon,
  FlagIcon,
  UnsnoozeIcon,
  TrashIcon,
  AlarmIcon,
  UrgentIcon,
  ReturnToIcon,
} from '../../icons';
import { isArrayWithItems } from '../../../utils/helpers';
import { getCanChangeWorkflow } from '../../../redux/selectors/permissions';
import { getAuthUserId } from '../../../redux/selectors/authUser';
import type { IPassedTask, IWorkflowClient, IWorkflowDetailsClient } from '../../../types/workflow';
import { EWorkflowStatus } from '../../../types/workflow';
import { NotificationManager } from '../../UI/Notifications';
import {
  setWorkflowResumed,
  setWorkflowFinished,
  deleteWorkflowAction,
  editWorkflow,
  returnWorkflowToTaskAction,
  cloneWorkflowAction,
  snoozeWorkflow,
} from '../../../redux/workflows/slice';
import { getSnoozeOptions } from '../utils/getSnoozeOptions';
import { getTemplateEditRoute } from '../../../utils/routes';
import { history } from '../../../utils/history';

import styles from './WorkflowControlls.css';

export interface IWorkflowControllsProps {
  workflow: IWorkflowClient | IWorkflowDetailsClient;
  timezone: string;
  onWorkflowDeleted?(): void;
  onWorkflowEnded?(): void;
  onWorkflowSnoozed?(workflow: IWorkflowClient): void;
  onWorkflowResumed?(): void;
  onWorkflowReturn?(): void;
  onChangeUrgent?(isChecked: boolean): void;
  children(options: TDropdownMenuOption[]): React.ReactNode;
}

export function WorkflowControllsComponents({
  workflow,
  timezone,
  onWorkflowDeleted,
  onWorkflowEnded,
  onWorkflowSnoozed,
  onWorkflowResumed,
  onWorkflowReturn,
  onChangeUrgent,
  children,
}: IWorkflowControllsProps) {
  const dispatch = useDispatch();
  const { formatMessage } = useIntl();
  const [isUrgent, setIsUrgent] = React.useState(workflow.isUrgent);

  const canControlWorkflow = useSelector(getCanChangeWorkflow(workflow.id));
  const authUserId = useSelector(getAuthUserId);

  const workflowId = workflow.id;
  const templateId = workflow.template?.id;
  const completedTasks = workflow?.completedTasks;
  const canStarterDelete =
    workflow.starterCanDelete && workflow.workflowStarter === authUserId && completedTasks.length === 0;
  const snoozeOptions = getSnoozeOptions(formatMessage, timezone);

  const canCloneWorkflow = Boolean(workflow.template?.isActive);
  const canEndWorkflow = workflow.finalizable && workflow.status !== EWorkflowStatus.Finished;
  const canSnoozeWorkflow = workflow.status === EWorkflowStatus.Running;
  const canResumeWorkflow = workflow.status === EWorkflowStatus.Snoozed || workflow.status === EWorkflowStatus.Finished;

  const handleOnClone = () => {
    if (!workflow.template) {
      NotificationManager.warning({
        title: 'workflows.no-template-access',
      });

      return;
    }

    dispatch(
      cloneWorkflowAction({
        workflowId,
        workflowName: workflow.name,
        templateId,
      }),
    );
  };

  const handleResumeWorkflow = () => {
    if (workflowId) {
      dispatch(
        setWorkflowResumed({
          workflowId,
          onSuccess: onWorkflowResumed,
        }),
      );
    }
  };

  const handleEndWorkflow = () => {
    if (workflowId) {
      dispatch(
        setWorkflowFinished({
          workflowId,
          onWorkflowEnded,
        }),
      );
    }
  };

  const handleDeleteWorkflow = () => {
    dispatch(deleteWorkflowAction({ workflowId, onSuccess: onWorkflowDeleted }));
  };

  const handleChangeUrgent = (isChecked: boolean) => {
    onChangeUrgent?.(isChecked);
    setIsUrgent(isChecked);
    dispatch(
      editWorkflow({
        typeChange: 'control',
        isUrgent: isChecked,
        workflowId,
      }),
    );
  };

  const handleOnReturn = (task: IPassedTask) => () => {
    dispatch(returnWorkflowToTaskAction({ workflowId, taskId: task.id, onSuccess: onWorkflowReturn }));
  };

  const handleEditTemplate = () => {
    if (templateId) {
      history.push(getTemplateEditRoute(templateId));
    }
  };

  const handleSnoozeWorkflow = (date: string) => {
    dispatch(
      snoozeWorkflow({
        workflowId,
        date,
        onSuccess: onWorkflowSnoozed,
      }),
    );
  };

  const deleteOption: TDropdownMenuOption = {
    label: formatMessage({ id: 'workflows.card-delete' }),
    onClick: handleDeleteWorkflow,
    Icon: TrashIcon,
    withConfirmation: true,
    isHidden: workflow.status === EWorkflowStatus.Aborted,
    withUpperline: canControlWorkflow,
    color: 'red',
    size: 'sm',
  };

  const options: TDropdownMenuOption[] = [
    {
      label: formatMessage({ id: 'workflows.card-resume' }),
      onClick: handleResumeWorkflow,
      Icon: UnsnoozeIcon,
      withConfirmation: true,
      isHidden: !canResumeWorkflow,
      color: 'green',
      size: 'sm',
    },
    {
      mapKey: 'workflows.card-urgent',
      label: (
        <div className={styles['urgent-wrapper']}>
          <span className={styles['urgent-text']}>{formatMessage({ id: 'workflows.card-urgent' })}</span>
          <Switch
            className={classnames('custom-switch custom-switch-primary custom-switch-small ml-auto')}
            checked={isUrgent}
            onChange={handleChangeUrgent}
            checkedChildren={null}
            unCheckedChildren={null}
          />
        </div>
      ),
      Icon: UrgentIcon,
      isHidden: workflow.status === EWorkflowStatus.Finished,
      size: 'sm',
    },
    {
      label: formatMessage({ id: 'workflows.card-return' }),
      isHidden: !isArrayWithItems(completedTasks),
      Icon: ReturnToIcon,
      subOptions: [...completedTasks].reverse().map((item, index) => {
        const taskIndex = String(completedTasks.length - index).padStart(2, '0');

        return {
          mapKey: `return-task-${item.name}-${taskIndex}`,
          label: (
            <div className={styles['task-item']}>
              <div className={styles['task-item__text']}>{item.name}</div>
              <div className={styles['task-item__index']}>{taskIndex}</div>
            </div>
          ),
          onClick: handleOnReturn(item),
          withConfirmation: true,
          size: 'lg',
        };
      }),
      size: 'sm',
    },
    {
      label: formatMessage({ id: 'workflows.card-snooze' }),
      Icon: AlarmIcon,
      isHidden: !canSnoozeWorkflow,
      subOptions: snoozeOptions.map((option) => {
        return {
          mapKey: `snooze-${option.title}-${option.dateISOString}`,
          label: (
            <>
              <span className={styles['dropdown-title']}>{option.title}</span>
              <span className={styles['dropdown-subtitle']}>{option.dateString}</span>
            </>
          ),
          onClick: () => handleSnoozeWorkflow(option.dateISOString),
          size: 'lg',
        };
      }),
      size: 'sm',
    },
    {
      label: formatMessage({ id: 'workflows.clone' }),
      onClick: handleOnClone,
      Icon: UnionIcon,
      isHidden: !canCloneWorkflow,
      size: 'sm',
    },
    {
      label: formatMessage({ id: 'workflows.edit-template' }),
      onClick: handleEditTemplate,
      Icon: PencilIcon,
      isHidden: !templateId,
      size: 'sm',
    },
    {
      label: formatMessage({ id: 'workflows.card-end-workflow' }),
      onClick: handleEndWorkflow,
      Icon: FlagIcon,
      withConfirmation: true,
      isHidden: !canEndWorkflow,
      size: 'sm',
    },
    deleteOption,
  ];

  const getAvailableOptions = () => {
    if (canControlWorkflow) {
      return options;
    }

    return canStarterDelete && workflow.status !== EWorkflowStatus.Aborted ? [deleteOption] : [];
  };

  return <>{children(getAvailableOptions())}</>;
}
