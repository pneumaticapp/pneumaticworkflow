import {
  actionChannel,
  all,
  call,
  cancelled,
  delay,
  fork,
  put,
  select,
  take,
  takeEvery,
  takeLatest,
} from 'redux-saga/effects';
import type { ActionChannelEffect, ActionPattern, CancelledEffect } from 'redux-saga/effects';
import { buffers } from 'redux-saga';

import {
  ETemplateActions,
  loadFromSystemSuccess,
  patchTemplate,
  saveTemplate,
  saveTemplateCanceled,
  saveTemplateFailed,
  saveTemplateSuccess,
  setAITemplateData,
  setAITemplateGenerationStatus,
  setTemplate,
  setTemplateStatus,
} from './actions';
import type {
  TCloneTemplate,
  TDeleteTemplate,
  TDiscardChanges,
  TGenerateAITemplate,
  TLoadTemplate,
  TLoadTemplateFromSystem,
  TPatchTask,
  TPatchTemplate,
  TSaveTemplate,
  TStopAITemplateGeneration,
} from './actions';

import { getIsUserSubsribed, getSubscriptionPlan, getUsers } from '../selectors/user';
import { createTemplate } from '../../api/createTemplate';
import { ERoutes } from '../../constants/routes';
import { getTemplateData } from '../selectors/template';
import { getTemplate } from '../../api/getTemplate';
import { getSystemTemplate } from '../../api/getSystemTemplate';
import { checkSomeRouteIsActive, history } from '../../utils/history';
import type { ITemplateClient, ITemplateRequest, ITemplateResponse } from '../../types/template';
import { logger } from '../../utils/logger';
import { NotificationManager } from '../../components/UI/Notifications';
import { updateTemplate } from '../../api/updateTemplate';
import { cleanTemplateReferences, getNormalizedTemplate, mapTemplateRequest } from '../../utils/template';
import { getErrorMessage, isPaidFeatureError, normalizeToCustomError } from '../../utils/getErrorMessage';
import {
  clearTemplateValidationErrors,
  removeTemplateValidationErrors,
  setTemplateValidationErrors,
} from '../templateValidation/slice';
import { createTemplateValidationError } from '../../utils/templates/getValidationErrorTarget';
import type { ITemplateValidationError } from '../templateValidation/types';
import { getTemplateValidationErrors } from '../selectors/templateValidation';
import { insertId } from '../../utils/templates/insertId';
import { ETemplateStatus } from './types';
import type { TUserListItem } from '../../types/user';
import { loadTemplateIntegrationsStats, loadTemplates } from '../templates/actions';
import { loadFieldsetsCatalog, loadFieldsetsCatalogSuccess, loadFieldsetsCatalogFailed } from '../fieldsets/slice';
import { getIsCatalogLoaded, getFieldsetsCatalogIsLoading } from '../selectors/fieldsets';
import { copyTemplate } from '../../api/copyTemplate';
import { deleteTemplate } from '../../api/deleteTemplate';
import { setGeneralLoaderVisibility } from '../general/actions';
import { generateAITemplate } from '../../api/generateAITemplate';
import { discardTemplateChanges } from '../../api/discardTemplateChanges';

function* setTemplateByTemplateResponse(template: ITemplateResponse) {
  const isSubscribed: ReturnType<typeof getIsUserSubsribed> = yield select(getIsUserSubsribed);
  const billingPlan: ReturnType<typeof getSubscriptionPlan> = yield select(getSubscriptionPlan);
  const users: ReturnType<typeof getUsers> = yield select(getUsers);

  const normalizedTemplate = getNormalizedTemplate(template, isSubscribed, users, billingPlan);
  yield put(setTemplate(normalizedTemplate));
}

export function* fetchTemplate({ payload: id }: TLoadTemplate) {
  if (!Number.isInteger(id)) {
    history.replace(ERoutes.Templates);
    NotificationManager.warning({ message: 'template.not-found' });

    return;
  }

  try {
    const template: ITemplateResponse = yield getTemplate(id);
    yield setTemplateByTemplateResponse(template);

    const isCatalogLoaded: ReturnType<typeof getIsCatalogLoaded> = yield select(getIsCatalogLoaded);
    const isCatalogLoading: ReturnType<typeof getFieldsetsCatalogIsLoading> =
      yield select(getFieldsetsCatalogIsLoading);

    if (!isCatalogLoaded && !isCatalogLoading) {
      yield put(loadFieldsetsCatalog());
    }

    if (!isCatalogLoaded) {
      yield take([loadFieldsetsCatalogSuccess.type, loadFieldsetsCatalogFailed.type]);
    }

    yield put(setTemplateStatus(ETemplateStatus.Saved));
    yield put(loadTemplateIntegrationsStats({ templates: [template.id] }));
  } catch (error) {
    logger.info('failed lo load template: ', error);
    NotificationManager.warning({ message: getErrorMessage(error) });
    history.replace(ERoutes.Main);
    yield put(setTemplateStatus(ETemplateStatus.LoadingFailed));
  }
}

function* patchTemplateSaga({ payload: { changedFields, onSuccess, onFailed } }: TPatchTemplate) {
  const template: ReturnType<typeof getTemplateData> = yield select(getTemplateData);

  yield put(setTemplateStatus(ETemplateStatus.Saving));

  const nonDeactivativeFields: (keyof ITemplateClient)[] = ['isActive', 'isPublic', 'publicUrl'];
  let shouldDeactivateTemplate = Object.keys(changedFields).some(
    (key) => !nonDeactivativeFields.includes(key as keyof ITemplateClient),
  );

  if (Object.keys(changedFields).length === 1 && 'kickoff' in changedFields) {
    shouldDeactivateTemplate =
      changedFields.kickoff?.description === template.kickoff.description ? shouldDeactivateTemplate : false;
  }

  const mergedTemplate: ITemplateClient = {
    ...template,
    ...changedFields,
    ...(shouldDeactivateTemplate && { isActive: false }),
  };

  const needsCleanup = 'tasks' in changedFields || 'kickoff' in changedFields;
  const newTemplate = needsCleanup ? cleanTemplateReferences(mergedTemplate) : mergedTemplate;

  yield put(setTemplate(newTemplate));
  yield delay(350);
  yield put(saveTemplate({ onSuccess, onFailed }));
}

function* patchTaskSaga({ payload: { taskUUID, changedFields } }: TPatchTask) {
  const template: ReturnType<typeof getTemplateData> = yield select(getTemplateData);

  const newTasks = template.tasks.map((task) => {
    if (task.uuid === taskUUID) {
      return { ...task, ...changedFields };
    }

    return task;
  });

  yield put(patchTemplate({ changedFields: { tasks: newTasks } }));
}

function* fetchTemplateFromSystem({ payload: id }: TLoadTemplateFromSystem) {
  try {
    const systemTemplate: ITemplateResponse = yield getSystemTemplate(id);
    const isSubscribed: ReturnType<typeof getIsUserSubsribed> = yield select(getIsUserSubsribed);
    const billingPlan: ReturnType<typeof getSubscriptionPlan> = yield select(getSubscriptionPlan);
    const users: ReturnType<typeof getUsers> = yield select(getUsers);
    const normalizedTemplate = getNormalizedTemplate(systemTemplate, isSubscribed, users, billingPlan);
    yield put(setTemplate(normalizedTemplate));
    yield put(loadFromSystemSuccess());
  } catch (error) {
    logger.info('fetch system template error : ', error);
    if (error && error.detail === 'Not found.') {
      history.replace(ERoutes.TemplatesCreate);
      NotificationManager.notifyApiError(error, { message: 'template.fetch-template-fail' });
    }

    yield put(setTemplateStatus(ETemplateStatus.LoadingFailed));
  }
}

const resolveCurrentValidationError = (
  template: ITemplateClient,
  error: ITemplateValidationError,
): ITemplateValidationError | null => {
  const current = createTemplateValidationError(template, error.apiName, error.message, error.target.section);

  return current && current.entitySnapshot === error.entitySnapshot ? current : null;
};

function* reportTemplateSaveError(error: unknown, submittedTemplate?: ITemplateClient) {
  const apiName = normalizeToCustomError(error)?.details?.api_name;
  const message = getErrorMessage(error);
  const editingTemplate: ReturnType<typeof getTemplateData> = yield select(getTemplateData);
  const validationError = apiName
    ? createTemplateValidationError(submittedTemplate || editingTemplate, apiName, message)
    : null;
  const currentValidationError = validationError
    ? createTemplateValidationError(editingTemplate, validationError.apiName, message, validationError.target.section)
    : null;

  if (
    !validationError ||
    !currentValidationError ||
    (submittedTemplate && submittedTemplate.id !== editingTemplate.id) ||
    currentValidationError.entitySnapshot !== validationError.entitySnapshot
  ) {
    NotificationManager.notifyApiError(error, {
      title: 'template.save-failed',
      message,
      timeOut: 0,
    });

    return;
  }

  const existingErrors: ITemplateValidationError[] = yield select(getTemplateValidationErrors);
  const preservedErrors = existingErrors.reduce<ITemplateValidationError[]>((acc, item) => {
    if (
      item.apiName === currentValidationError.apiName &&
      item.target.section === currentValidationError.target.section
    ) {
      return acc;
    }

    const refreshed = resolveCurrentValidationError(editingTemplate, item);
    if (refreshed) acc.push(refreshed);

    return acc;
  }, []);

  yield put(setTemplateValidationErrors([currentValidationError, ...preservedErrors]));
}

function* syncTemplateValidationErrors(savedTemplate: ITemplateClient, isSavedAsActive: boolean) {
  const validationErrors: ITemplateValidationError[] = yield select(getTemplateValidationErrors);
  if (validationErrors.length === 0) return;

  if (isSavedAsActive) {
    yield put(clearTemplateValidationErrors());

    return;
  }

  const staleErrorKeys = validationErrors
    .filter((error) => !resolveCurrentValidationError(savedTemplate, error))
    .map(({ apiName, target }) => ({ apiName, section: target.section }));

  if (staleErrorKeys.length > 0) {
    yield put(removeTemplateValidationErrors(staleErrorKeys));
  }
}

function* createOrUpdateTemplate(
  template: ITemplateRequest,
  isSubscribed: boolean,
  users: TUserListItem[],
  submittedTemplate?: ITemplateClient,
) {
  try {
    const saveTemplatePromise = !template.id ? createTemplate(template) : updateTemplate(template.id, template);
    const result: ITemplateResponse = yield saveTemplatePromise;
    const billingPlan: ReturnType<typeof getSubscriptionPlan> = yield select(getSubscriptionPlan);

    return getNormalizedTemplate(result, isSubscribed, users, billingPlan);
  } catch (error) {
    if (isPaidFeatureError(error)) {
      yield put(saveTemplateCanceled());

      return;
    }

    logger.error('failed to save template:', error);
    yield call(reportTemplateSaveError, error, submittedTemplate);
    yield put(saveTemplateFailed());

    return null;
  }
}

function* fetchSaveTemplate(onSuccess?: () => void, onFailed?: () => void) {
  const isTemplatePage = checkSomeRouteIsActive(
    ERoutes.TemplateView,
    ERoutes.TemplatesCreate,
    ERoutes.TemplatesCreateAI,
    ERoutes.TemplatesEdit,
    ERoutes.Templates,
  );

  if (!isTemplatePage) return;

  const isSubscribed: ReturnType<typeof getIsUserSubsribed> = yield select(getIsUserSubsribed);
  const users: ReturnType<typeof getUsers> = yield select(getUsers);

  const editingTemplate: ReturnType<typeof getTemplateData> = yield select(getTemplateData);
  const templateRequest = mapTemplateRequest(editingTemplate);

  const savedTemplate: ITemplateClient | null = yield createOrUpdateTemplate(
    templateRequest,
    isSubscribed,
    users,
    editingTemplate,
  );
  const lastTemplateState: ReturnType<typeof getTemplateData> = yield select(getTemplateData);

  if (!savedTemplate) {
    yield put(setTemplate({ ...lastTemplateState, isActive: false }));

    onFailed?.();

    return;
  }

  const isTemplateCreated = !templateRequest.id;

  const newTemplateState: ITemplateClient = {
    ...insertId(lastTemplateState, savedTemplate),
    updatedBy: savedTemplate.updatedBy,
    dateUpdated: savedTemplate.dateUpdated,
    publicUrl: savedTemplate.publicUrl,
    embedUrl: savedTemplate.embedUrl,
    owners: savedTemplate.owners ?? lastTemplateState.owners,
    kickoff: {
      ...lastTemplateState.kickoff,
      fieldsets: savedTemplate.kickoff.fieldsets,
    },
    tasks: (() => {
      const savedTasksMap = new Map(savedTemplate.tasks.map((task) => [task.apiName, task]));
      return lastTemplateState.tasks.map((task) => ({
        ...task,
        ancestors: savedTasksMap.get(task.apiName)?.ancestors || [],
        fieldsets: savedTasksMap.get(task.apiName)?.fieldsets || task.fieldsets,
      }));
    })(),
  };

  yield put(setTemplate(newTemplateState));
  if (editingTemplate.id === lastTemplateState.id) {
    yield call(
      syncTemplateValidationErrors,
      newTemplateState,
      Boolean(templateRequest.isActive && savedTemplate.isActive),
    );
  }

  if (isTemplateCreated) {
    const redirectUrl = ERoutes.TemplatesEdit.replace(':id', String(savedTemplate.id));
    history.replace(redirectUrl);
  }

  yield put(saveTemplateSuccess());
  onSuccess?.();
}

function* handleCloneTemplate({ payload: { templateId } }: TCloneTemplate) {
  try {
    yield put(setGeneralLoaderVisibility(true));
    const clonedTemplate: ITemplateResponse = yield call(copyTemplate, templateId);

    if (clonedTemplate) {
      history.replace(ERoutes.TemplatesEdit.replace(':id', String(clonedTemplate.id)));
      NotificationManager.success({ title: 'template.success-copy' });
    }
  } catch (error) {
    NotificationManager.warning({
      title: 'template.fail-copy',
      message: getErrorMessage(error),
    });
  } finally {
    yield put(setGeneralLoaderVisibility(false));
  }
}

function* handleDeleteTemplate({ payload: { templateId } }: TDeleteTemplate) {
  try {
    yield put(setGeneralLoaderVisibility(true));
    yield deleteTemplate(templateId);
    NotificationManager.success({ title: 'template.success-delete' });

    if (checkSomeRouteIsActive(ERoutes.Templates)) {
      yield put(loadTemplates(0));

      return;
    }

    history.push(ERoutes.Templates);
  } catch (err) {
    NotificationManager.warning({
      title: 'template.fail-delete',
      message: getErrorMessage(err),
    });
  } finally {
    yield put(setGeneralLoaderVisibility(false));
  }
}

function* generateAITemplateSaga(action: TGenerateAITemplate | TStopAITemplateGeneration) {
  if (action.type === ETemplateActions.StopAITemplateGeneration) {
    yield put(setAITemplateGenerationStatus('initial'));
    yield put(setAITemplateData({ template: null }));

    return;
  }

  const {
    payload: { description: templateDescription },
  } = action;

  const isSubscribed: ReturnType<typeof getIsUserSubsribed> = yield select(getIsUserSubsribed);
  const billingPlan: ReturnType<typeof getSubscriptionPlan> = yield select(getSubscriptionPlan);
  const users: ReturnType<typeof getUsers> = yield select(getUsers);

  const abortController = new AbortController();

  try {
    yield put(setAITemplateGenerationStatus('generating'));
    const generatedTemplate: ITemplateResponse = yield generateAITemplate(templateDescription, abortController.signal);
    yield put(
      setAITemplateData({ template: getNormalizedTemplate(generatedTemplate, isSubscribed, users, billingPlan) }),
    );
    yield put(setAITemplateGenerationStatus('generated'));
  } catch (error) {
    yield put(setAITemplateGenerationStatus('initial'));
    logger.error('failed to generate AI template:', error);
    NotificationManager.notifyApiError(error, { message: getErrorMessage(error) });
  } finally {
    const cancel: CancelledEffect = yield cancelled();
    if (cancel) {
      abortController.abort();
    }
  }
}

function applyAITemplateSaga() {
  history.push(ERoutes.TemplatesCreateAI);
}

function* discardChangesSaga({ payload: { templateId, onSuccess } }: TDiscardChanges) {
  try {
    yield put(setGeneralLoaderVisibility(true));
    yield discardTemplateChanges({ templateId });
    onSuccess?.();
  } catch (err) {
    NotificationManager.warning({ message: getErrorMessage(err) });
  } finally {
    yield put(setGeneralLoaderVisibility(false));
  }
}

export function* watchFetchTemplate() {
  yield takeEvery(ETemplateActions.Load, fetchTemplate);
}

export function* watchPatchTemplate() {
  yield takeLatest(ETemplateActions.PatchTemplate, patchTemplateSaga);
}

export function* watchPatchTask() {
  yield takeLatest(ETemplateActions.PatchTask, patchTaskSaga);
}

export function* watchFetchTemplateFromSystem() {
  yield takeEvery(ETemplateActions.LoadFromSystem, fetchTemplateFromSystem);
}

export function* watchSaveTemplate() {
  const autosaveChannel: ActionPattern<ActionChannelEffect> = yield actionChannel(
    ETemplateActions.Save,
    buffers.sliding(1),
  );
  while (true) {
    const { payload }: TSaveTemplate = yield take(autosaveChannel);
    yield call(fetchSaveTemplate, payload?.onSuccess, payload?.onFailed);
  }
}

export function* watchCloneTemplate() {
  yield takeEvery(ETemplateActions.CloneTemplate, handleCloneTemplate);
}

export function* watchDeleteTemplate() {
  yield takeEvery(ETemplateActions.DeleteTemplate, handleDeleteTemplate);
}

export function* watchGenerateAITemplate() {
  yield takeLatest(
    [ETemplateActions.GenerateAITemplate, ETemplateActions.StopAITemplateGeneration],
    generateAITemplateSaga,
  );
}

export function* applyAITemplate() {
  yield takeEvery(ETemplateActions.ApplyAITemplate, applyAITemplateSaga);
}

export function* watchDiscardChanges() {
  yield takeEvery(ETemplateActions.DiscardChanges, discardChangesSaga);
}

export function* rootSaga() {
  yield all([
    fork(watchFetchTemplate),
    fork(watchFetchTemplateFromSystem),
    fork(watchSaveTemplate),
    fork(watchPatchTemplate),
    fork(watchPatchTask),
    fork(watchCloneTemplate),
    fork(watchDeleteTemplate),
    fork(watchGenerateAITemplate),
    fork(applyAITemplate),
    fork(watchDiscardChanges),
  ]);
}
