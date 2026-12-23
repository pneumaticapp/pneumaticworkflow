import React, { useMemo } from 'react';
import { useSelector } from 'react-redux';

import { getTimezone } from '../../redux/selectors/authUser';
import { ETaskCardState } from '../../redux/task/types';
import { EInputNameBackgroundColor } from '../../types/workflow';
import { isArrayWithItems } from '../../utils/helpers';
import { IntlMessages } from '../IntlMessages';
import { MergedOutputList } from '../MergedOutputList';
import { getVisibleFieldsByShowRules } from '../../utils/fieldShowVisibility';
import type { ITaskOutputFieldsProps } from './types';

import styles from './TaskCard.css';

export function TaskOutputFields({
  accountId,
  editField,
  editFieldsetField,
  fieldsetOutputValues,
  isDisabled,
  onUploadStateChange,
  outputValues,
  status,
  taskId,
}: ITaskOutputFieldsProps) {
  const timezone = useSelector(getTimezone);

  const { visibleFields: visibleOutputs, visibleFieldsets } = useMemo(
    () => getVisibleFieldsByShowRules(outputValues, fieldsetOutputValues, timezone),
    [outputValues, fieldsetOutputValues, timezone],
  );

  if (
    (!isArrayWithItems(visibleOutputs) && !isArrayWithItems(visibleFieldsets)) ||
    status === ETaskCardState.Completed
  ) {
    return null;
  }

  return (
    <div className={styles['task-output']}>
      <p className={styles['task-output__title']}>
        <IntlMessages id="tasks.task-outputs-fill-help" />
      </p>
      <MergedOutputList
        key={taskId}
        fields={visibleOutputs}
        fieldsets={visibleFieldsets}
        onEditField={editField}
        onEditFieldsetField={editFieldsetField}
        labelBackgroundColor={EInputNameBackgroundColor.OrchidWhite}
        fieldClassName={styles['task-output__field']}
        accountId={accountId}
        isDisabled={isDisabled}
        onUploadStateChange={onUploadStateChange}
      />
    </div>
  );
}
