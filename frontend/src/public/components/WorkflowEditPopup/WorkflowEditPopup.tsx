import type { FormEvent, MouseEvent } from 'react';
import React, { useState, useMemo } from 'react';
import classnames from 'classnames';
import { Form, Modal, ModalBody, ModalHeader } from 'reactstrap';
import { useIntl } from 'react-intl';
import Switch from 'rc-switch';

import { ERoutes } from '../../constants/routes';

import { history } from '../../utils/history';
import { IntlMessages } from '../IntlMessages';
import type { IRunWorkflow } from '../../types/workflow';
import { EInputNameBackgroundColor } from '../../types/workflow';
import type { IExtraField } from '../../types/template';
import type { IFieldsetRuntime } from '../../types/fieldset';
import { getPluralNoun, isArrayWithItems } from '../../utils/helpers';
import { getEditedFields } from '../TemplateEdit/ExtraFields/utils/getEditedFields';
import { MergedOutputList } from '../MergedOutputList';

import { getInitialKickoff } from './utils/getInitialKickoff';
import { PlayLogoIcon } from '../icons';
import { validateWorkflowName } from '../../utils/validators';
import { checkExtraFieldsAreValid } from './utils/areKickoffFieldsValid';
import { updateFieldsHidden, getVisibleFields } from '../../utils/fieldShowVisibility';
import { Button } from '../UI/Buttons/Button';
import { RichText } from '../RichText';
import { SectionTitle } from '../UI';
import { DateFormat } from '../UI/DateFormat';
import { reactElementToText } from '../../utils/reactElementToText';

import styles from '../Templates/Templates.css';

import { useWorkflowNameVariables } from '../TemplateEdit/TaskForm/utils/getTaskVariables';
import { InputWithVariables } from '../TemplateEdit/InputWithVariables';

export interface INullableWorkflowEditPopupProps {
  timezone: string;
  isAdmin: boolean;
  isOpen: boolean;
  isLoading: boolean;
  workflow: IRunWorkflow | null;
  accountId: number;
  closeModal(): void;
  onRunWorkflow(value: IRunWorkflow): void;
}

export interface IWorkflowEditPopupProps extends Omit<INullableWorkflowEditPopupProps, 'workflow'> {
  workflow: IRunWorkflow;
}

export function WorkflowEditPopup({ workflow, ...restProps }: INullableWorkflowEditPopupProps) {
  if (!workflow) {
    return null;
  }

  return <WorkflowEditPopupComponent workflow={workflow} {...restProps} />;
}

function WorkflowEditPopupComponent({
  timezone,
  isOpen,
  isLoading,
  workflow,
  accountId,
  isAdmin,
  closeModal,
  onRunWorkflow,
}: IWorkflowEditPopupProps) {
  const variables = useWorkflowNameVariables(workflow.kickoff);

  const { formatMessage } = useIntl();

  const [workflowName, changeWorkflowName] = useState(
    workflow.wfNameTemplate || `${reactElementToText(<DateFormat />)} — ${workflow.name}`,
  );
  const [kickoffState, setKickoffState] = useState(getInitialKickoff(workflow.kickoff));
  const [fieldsetStates, setFieldsetStates] = useState<IFieldsetRuntime[]>(workflow.loadedFieldsets || []);

  const [isUrgent, setIsUrgent] = useState(false);

  const handleEditField = (apiName: string) => (changedProps: Partial<IExtraField>) => {
    setKickoffState((prevKickoff) => {
      const newFields = getEditedFields(prevKickoff.fields, apiName, changedProps);

      return { ...prevKickoff, fields: newFields };
    });
  };

  const handleEditFieldsetField = (apiName: string) => (changedProps: Partial<IExtraField>) => {
    setFieldsetStates((prevFieldsets) =>
      prevFieldsets.map((fs) => ({
        ...fs,
        fields: getEditedFields(fs.fields, apiName, changedProps),
      })),
    );
  };

  const { fields: updatedKickoffFields, fieldsets: updatedFieldsets } = useMemo(
    () => updateFieldsHidden(kickoffState?.fields || [], fieldsetStates, timezone),
    [kickoffState?.fields, fieldsetStates, timezone],
  );

  const { visibleFields: visibleKickoffFields, visibleFieldsets } = getVisibleFields(
    updatedKickoffFields,
    updatedFieldsets,
  );

  const isWorkflowsStartButtonDisabled =
    isLoading ||
    Boolean(validateWorkflowName(workflowName)) ||
    !checkExtraFieldsAreValid(visibleKickoffFields) ||
    visibleFieldsets.some((fieldset) => !checkExtraFieldsAreValid(fieldset.fields));

  const handleToggleIsUrgent = () => setIsUrgent(!isUrgent);

  const renderUrgentSwitch = () => {
    const handleSwitch = () => {
      handleToggleIsUrgent?.();
    };

    return (
      <div className={styles['urgent-switch']}>
        <div className={styles['urgent-switch__label']}>{formatMessage({ id: 'workflows.card-urgent' })}</div>
        <Switch
          className={classnames(
            'custom-switch custom-switch-primary custom-switch-small ml-auto',
            styles['urgent-switch__switch'],
          )}
          checkedChildren={null}
          unCheckedChildren={null}
          onChange={handleSwitch}
          checked={isUrgent}
        />
      </div>
    );
  };

  const renderModalHeader = () => {
    return (
      <ModalHeader className={styles['popup-header']} toggle={closeModal}>
        <div className={styles['popup-pretitle']}>
          <IntlMessages id="templates.popup-header-info" />
        </div>
        <div className={styles['popup-title']}>
          {isUrgent ? (
            <div className="urgent-badge">
              <IntlMessages id="workflows.card-urgent" />
            </div>
          ) : null}
          <div className={styles['popup-title__name']}>{workflow.name}</div>
        </div>
        {workflow.description && (
          <RichText
            text={workflow.description}
            embedVideos={false}
            maxLines={5}
            className={styles['popup-description']}
          />
        )}
        <div className={styles['workflow-modal-info']}>
          <div className={styles['workflow-modal-info__stats']}>
            {workflow.tasksCount && (
              <div>
                <span className={styles['workflow-modal-info__stats-amount']}>{workflow.tasksCount}</span>
                &nbsp;
                <span>
                  {getPluralNoun({
                    counter: workflow.tasksCount,
                    single: 'step',
                    plural: 'steps',
                  })}
                </span>
              </div>
            )}

            {workflow.performersCount && (
              <div>
                <span className={styles['workflow-modal-info__stats-amount']}>{workflow.performersCount}</span>
                &nbsp;
                <span>
                  {getPluralNoun({
                    counter: workflow.performersCount,
                    single: 'performer',
                    plural: 'performers',
                  })}
                </span>
              </div>
            )}
          </div>

          {renderUrgentSwitch()}
        </div>
      </ModalHeader>
    );
  };

  const renderTemplateEditButton = () => {
    const redirectToWorkflowEdit = (e: MouseEvent) => {
      e.preventDefault();
      const redirectUrl = ERoutes.TemplatesEdit.replace(':id', String(workflow.id));

      if (!history.location.pathname.includes(redirectUrl)) {
        history.push(redirectUrl);
      }

      closeModal();
    };

    return (
      <Button
        buttonStyle="transparent-black"
        onClick={redirectToWorkflowEdit}
        label={formatMessage({ id: 'templates.edit-template' })}
        className={styles['popup-buttons__button_edit-template']}
        size="md"
      />
    );
  };

  const handleRunWorkflow = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const allFieldsetFields = updatedFieldsets.flatMap((fieldset) => fieldset.fields);
    const mergedKickoff = {
      ...kickoffState,
      fields: [...updatedKickoffFields, ...allFieldsetFields],
    };
    onRunWorkflow({
      ...workflow,
      kickoff: mergedKickoff,
      name: workflowName,
      isUrgent,
      dueDate: undefined,
    });
  };

  return (
    <div className={styles['popup']}>
      <Modal
        isOpen={isOpen}
        backdrop="static"
        wrapClassName={classnames('processes-workflows-popup', styles['workflows-modal'])}
      >
        <Form onSubmit={handleRunWorkflow}>
          {renderModalHeader()}
          <ModalBody className={styles['popup-body']}>
            <div className={styles['modal-body_hint']}>
              <IntlMessages id="templates.body-hint" />
            </div>

            <InputWithVariables
              title={formatMessage({ id: 'templates.start-name' })}
              listVariables={variables}
              templateVariables={variables}
              showInsertButton={false}
              value={workflowName || ''}
              onChange={(value) => {
                changeWorkflowName(value);

                return Promise.resolve(value);
              }}
              className={styles['workflow-name-field']}
              toolipText={formatMessage({ id: 'kickoff.workflow-name-tooltip' })}
              foregroundColor="beige"
            />
            {kickoffState && (isArrayWithItems(visibleKickoffFields) || isArrayWithItems(visibleFieldsets)) && (
              <div className={styles['popup__kickoff']}>
                <SectionTitle className={styles['section-title']}>
                  {formatMessage({ id: 'template.kick-off-form-title' })}
                </SectionTitle>

                {kickoffState.description && (
                  <span className={styles['kickoff__description']}>
                    <RichText text={kickoffState.description} />
                  </span>
                )}
                <div className={styles['kickoff__inputs']}>
                  <MergedOutputList
                    fields={visibleKickoffFields || []}
                    fieldsets={visibleFieldsets}
                    onEditField={handleEditField}
                    onEditFieldsetField={handleEditFieldsetField}
                    labelBackgroundColor={EInputNameBackgroundColor.OrchidWhite}
                    fieldClassName={styles['kickoff-extra-field']}
                    accountId={accountId}
                  />
                </div>
              </div>
            )}

            <div className={styles['popup-buttons']}>
              <Button
                buttonStyle="yellow"
                type="submit"
                disabled={isWorkflowsStartButtonDisabled}
                icon={PlayLogoIcon}
                label={formatMessage({ id: 'templates.start-submit' })}
                className={styles['popup-buttons__button']}
                size="md"
                isLoading={isLoading}
              />

              {isAdmin && renderTemplateEditButton()}
            </div>
          </ModalBody>
        </Form>
      </Modal>
    </div>
  );
}
