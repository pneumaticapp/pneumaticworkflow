import React, { useMemo } from 'react';
import type { IntlShape } from 'react-intl';
import { useDispatch, useSelector } from 'react-redux';

import { getEmptyField } from './utils/getEmptyField';
import { KickoffShareForm } from './KickoffShareForm';
import { isKickoffCleared } from './utils/isKickoffCleared';
import { getFieldsWithFilteredRulesets } from '../../Fieldsets/FieldsetDetails/utils';
import { FieldsetIconPicker } from '../TaskOutputFlow/FieldsetIconPicker';
import {
  buildMergedTaskOutputRows,
  buildRowsWithAddedFieldset,
  buildRowsWithRemovedFieldset,
  createFieldsetBinding,
  moveMergedRow,
  normalizeMergedTaskOutputOrders,
} from '../TaskOutputFlow/mergeTaskOutputFlow';
import type { TMergedTaskOutputRow } from '../TaskOutputFlow/mergeTaskOutputFlow';
import { MergedOutputRows } from '../TaskOutputFlow/MergedOutputRows';

import { KickoffMenu } from './KickoffMenu';
import { IntlMessages } from '../../IntlMessages';
import { ETemplateParts } from '../../../types/template';
import type { EExtraFieldType, IExtraField, ITemplateKickoffClient, ITemplateClient } from '../../../types/template';
import type { IFieldsetCatalogItem } from '../../../types/fieldset';
import { isArrayWithItems } from '../../../utils/helpers';
import { ExtraFieldsMap } from '../ExtraFields/utils/ExtraFieldsMap';
import { ExtraFieldIcon } from '../ExtraFields/utils/ExtraFieldIcon';
import { getEditedFields } from '../ExtraFields/utils/getEditedFields';
import type { ETemplateStatus } from '../../../redux/template/types';
import { ExtraFieldsLabels } from '../ExtraFields/utils/ExtraFieldsLabels';
import { getEmptyKickoff } from '../../../utils/template';
import { useHashLink } from '../../../hooks/useHashLink';
import { useWorkflowNameVariables } from '../TaskForm/utils/getTaskVariables';
import { getFieldsetsCatalogIsLoading } from '../../../redux/selectors/fieldsets';
import { FieldsetOutputsPreview } from '../FieldsetOutputsPreview/FieldsetOutputsPreview';

import { useOpenOnValidationError } from '../TemplateValidationError';
import styles from './KickoffRedux.css';
import { patchTemplate } from '../../../redux/actions';
import { InputWithVariables } from '../InputWithVariables';
import { useDatasetOptions } from '../ExtraFields/utils/useDatasetOptions';
import { useFieldRuleModal } from '../../Fieldsets/FieldsetDetails/useFieldRuleModal';
import { FieldRuleModal } from '../../Fieldsets/FieldsetDetails/FieldRuleModal';

export interface IKickoffReduxProps {
  template: ITemplateClient;
  intl: IntlShape;
  accountId: number;
  templateStatus: ETemplateStatus;
  setKickoff(value: ITemplateKickoffClient): void;
  forceOpen?: boolean;
  embedded?: boolean;
  onOpenChange?(isOpen: boolean): void;
}

export function KickoffRedux({
  template: { kickoff, wfNameTemplate },
  intl: { formatMessage },
  setKickoff,
  accountId,
  forceOpen = false,
  embedded = false,
  onOpenChange,
}: IKickoffReduxProps) {
  const dispatch = useDispatch();
  const [isOpen, setIsOpen] = React.useState(forceOpen || embedded);

  React.useEffect(() => {
    if (forceOpen || embedded) {
      setIsOpen(true);
    }
  }, [forceOpen, embedded]);
  const containerRef = React.useRef<HTMLDivElement | null>(null);
  const variables = useWorkflowNameVariables(kickoff);
  const datasetOptions = useDatasetOptions(kickoff.fields);
  const fieldsetsCatalogLoading = useSelector(getFieldsetsCatalogIsLoading);

  const mergedRows = useMemo(
    () => buildMergedTaskOutputRows(kickoff.fields || [], kickoff.fieldsets || []),
    [kickoff.fields, kickoff.fieldsets],
  );

  const handleFieldsUpdate = (newFields: IExtraField[]) => {
    handleChangeKickoff({ ...kickoff, fields: newFields });
  };

  const { openFieldRule, handleDeleteFieldRuleset, fieldRuleModalProps } = useFieldRuleModal(
    kickoff.fields,
    handleFieldsUpdate,
  );

  const editTemplate = (templateFields: Partial<ITemplateClient>) => {
    dispatch(patchTemplate({ changedFields: templateFields }));
  };

  useOpenOnValidationError(null, () => setIsOpen(true));

  useHashLink([
    {
      element: containerRef,
      hash: ETemplateParts.Share,
      handle: () => {
        setIsOpen(true);
      },
    },
  ]);

  const toggleExpanded = () => {
    if (embedded) {
      onOpenChange?.(false);
      return;
    }

    const nextIsOpen = !isOpen;
    setIsOpen(nextIsOpen);
    onOpenChange?.(nextIsOpen);
  };

  const handleChangeKickoff = (newKickoff: ITemplateKickoffClient) => {
    setKickoff(newKickoff);
  };

  const handleClearKickoff = () => {
    const newKickoff = { ...getEmptyKickoff() };
    setKickoff(newKickoff);
  };

  const handleCreateField = (type: EExtraFieldType) => {
    const newField = getEmptyField(type, formatMessage, -1);
    const nextFields = [...kickoff.fields, newField];
    const rows = buildMergedTaskOutputRows(nextFields, kickoff.fieldsets || []);
    saveOutputOrders(rows, nextFields);
  };

  const handleEditField = (apiName: string) => (changedProps: Partial<IExtraField>) => {
    const newFields = getEditedFields(kickoff.fields, apiName, changedProps);
    handleChangeKickoff({ ...kickoff, fields: newFields });
  };

  const saveOutputOrders = (rows: TMergedTaskOutputRow[], allFields?: IExtraField[]) => {
    const { nextFields, nextFieldsets } = normalizeMergedTaskOutputOrders(rows, allFields ?? kickoff.fields);
    handleChangeKickoff({ ...kickoff, fields: nextFields, fieldsets: nextFieldsets });
  };

  const handleAddKickoffFieldset = (fieldsetCatalogItem: IFieldsetCatalogItem) => {
    const newFieldsetBinding = createFieldsetBinding(fieldsetCatalogItem);
    const rows = buildRowsWithAddedFieldset(kickoff.fields, kickoff.fieldsets || [], newFieldsetBinding);
    if (rows) saveOutputOrders(rows);
  };

  const handleRemoveFieldset = (apiNameBinding: string) => {
    const rows = buildRowsWithRemovedFieldset(kickoff.fields, kickoff.fieldsets || [], apiNameBinding);
    saveOutputOrders(rows);
  };
  const handleDeleteField = (apiName: string) => {
    const filteredFields = (kickoff.fields || []).filter((f) => f.apiName !== apiName);
    const nextFields = getFieldsWithFilteredRulesets(filteredFields, apiName);
    const rows = buildMergedTaskOutputRows(nextFields, kickoff.fieldsets || []);
    saveOutputOrders(rows, nextFields);
  };

  const handleMoveMergedIndex = (index: number, direction: 'up' | 'down') => {
    const moved = moveMergedRow(mergedRows, index, direction);
    saveOutputOrders(moved);
  };

  const handleEditFieldsetTitle = (apiNameBinding: string, title: string) => {
    const nextFieldsets = (kickoff.fieldsets || []).map((fieldset) =>
      fieldset.apiNameBinding === apiNameBinding ? { ...fieldset, title } : fieldset,
    );
    handleChangeKickoff({ ...kickoff, fieldsets: nextFieldsets });
  };

  const renderKickoffForm = () => {
    const isFormEmpty = !isArrayWithItems(kickoff.fields) && !(kickoff.fieldsets || []).length && !kickoff.description;

    return (
      <>
        <div className={styles['workflow-name-field-container']}>
          <p className={styles['section-title']}>{formatMessage({ id: 'template.kick-off-form-workflow-name' })}</p>

          <InputWithVariables
            listVariables={variables}
            templateVariables={variables}
            showInsertButton
            value={wfNameTemplate || ''}
            onChange={(value: string) => {
              editTemplate({
                wfNameTemplate: value,
              });

              return Promise.resolve(value);
            }}
            className={styles['workflow-name-field']}
            toolipText={formatMessage({ id: 'kickoff.workflow-name-tooltip' })}
          />
        </div>

        <p className={styles['kick-off__subtitle']}>
          <IntlMessages id="template.kick-off-form-input-title" />
        </p>

        <div className={styles['components']}>
          {ExtraFieldsMap.map((x) => (
            <ExtraFieldIcon {...x} key={x.id} onClick={() => handleCreateField(x.id)} />
          ))}
          <FieldsetIconPicker
            fieldsetsCatalogLoading={fieldsetsCatalogLoading}
            onSelectFieldset={handleAddKickoffFieldset}
          />
        </div>
        {!isFormEmpty && (
          <div className={styles['fields']}>
            <MergedOutputRows
              mergedRows={mergedRows}
              onDeleteField={handleDeleteField}
              onMoveRow={handleMoveMergedIndex}
              onEditField={handleEditField}
              onRemoveFieldset={handleRemoveFieldset}
              datasetOptions={datasetOptions}
              accountId={accountId}
              formatMessage={formatMessage}
              onEditFieldsetTitle={handleEditFieldsetTitle}
              onOpenFieldRules={openFieldRule}
              onDeleteFieldRuleset={handleDeleteFieldRuleset}
            />
          </div>
        )}

        <KickoffShareForm className={styles['share-form']} />
      </>
    );
  };

  const renderKickoffLabels = () => {
    const { fields, fieldsets } = kickoff;
    const hasFieldsetChips = (fieldsets || []).some((taskFieldset) => isArrayWithItems(taskFieldset.fields));

    if (!isArrayWithItems(fields) && !hasFieldsetChips) {
      return null;
    }

    return (
      <div
        className={styles['description__short']}
        onClick={toggleExpanded}
        onKeyDown={(e) => {
          if (e.key === 'Enter' || e.key === ' ') {
            toggleExpanded();
          }
        }}
        tabIndex={0}
        role="button"
        aria-label="Toggle expand"
      >
        {isArrayWithItems(fields) && <ExtraFieldsLabels extraFields={fields} />}
        <FieldsetOutputsPreview fieldsets={fieldsets || []} />
      </div>
    );
  };

  return (
    <div
      className={embedded ? `${styles['kick-off']} ${styles['kick-off--embedded']}` : styles['kick-off']}
      ref={containerRef}
    >
      <KickoffMenu
        isKickoffOpen={isOpen}
        isClearDisabled={isKickoffCleared(kickoff)}
        toggleKickoff={toggleExpanded}
        clearForm={handleClearKickoff}
      />
      <div
        className={styles['header']}
        onClick={embedded ? undefined : toggleExpanded}
        onKeyDown={
          embedded
            ? undefined
            : (e) => {
                if (e.key === 'Enter' || e.key === ' ') {
                  toggleExpanded();
                }
              }
        }
        tabIndex={embedded ? undefined : 0}
        role={embedded ? undefined : 'button'}
        aria-label={embedded ? undefined : 'Toggle expand'}
      >
        <span className={styles['title']}>
          <IntlMessages id="template.kick-off-form-title" />
        </span>
      </div>

      {isOpen ? renderKickoffForm() : renderKickoffLabels()}

      {fieldRuleModalProps.fieldType && (
        <FieldRuleModal {...fieldRuleModalProps} fieldType={fieldRuleModalProps.fieldType} />
      )}
    </div>
  );
}
