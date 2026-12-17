import { runSaga, stdChannel } from 'redux-saga';
import { call } from 'redux-saga/effects';

import { watchSaveTemplate } from '../saga';
import { ETemplateActions } from '../actions';
import { initialTemplate } from '../reducer';
import { updateTemplate } from '../../../api/updateTemplate';
import { checkSomeRouteIsActive } from '../../../utils/history';
import { NotificationManager } from '../../../components/UI/Notifications';
import { ESubscriptionPlan } from '../../../types/account';
import { EExtraFieldType, ITemplate, ITemplateClient } from '../../../types/template';
import { makeExtraField } from '../../../__stubs__/fields.factory';
import { makeFieldsetBindingClient } from '../../../__stubs__/fieldsets.factory';
import { makeKickoffClient, makeTemplateTaskClient } from '../../../__stubs__/templates.factory';
import { ETaskFormParts } from '../../../components/TemplateEdit/types';
import templateValidationReducer, {
  clearTemplateValidationErrors,
  removeTemplateValidationErrors,
  setTemplateValidationErrors,
} from '../../templateValidation/slice';
import { getValidationErrorEntitySnapshot } from '../../../utils/templates/getValidationErrorTarget';
import type { ITemplateValidationError } from '../../templateValidation/types';

jest.mock('../../../utils/getConfig', () => ({
  getBrowserConfigEnv: jest.fn().mockReturnValue({ api: { urls: { templates: '/templates' } } }),
}));

jest.mock('../../../utils/history', () => ({
  history: { replace: jest.fn() },
  checkSomeRouteIsActive: jest.fn(),
}));

jest.mock('../../../components/UI/Notifications', () => ({
  NotificationManager: { warning: jest.fn(), notifyApiError: jest.fn() },
}));

jest.mock('../../../utils/logger', () => ({
  logger: { info: jest.fn(), error: jest.fn() },
}));

jest.mock('../../../utils/template', () => ({
  ...jest.requireActual('../../../utils/template'),
  cleanTemplateReferences: jest.fn((template: ITemplate) => template),
  getNormalizedTemplate: jest.fn((template: ITemplate) => template),
  mapTemplateRequest: jest.fn((template: ITemplate) => template),
}));

jest.mock('../../../api/updateTemplate', () => ({
  updateTemplate: jest.fn(),
}));

jest.mock('../../../api/createTemplate', () => ({
  createTemplate: jest.fn(),
}));

jest.mock('../../../utils/templates/insertId', () => ({
  insertId: jest.fn((lastState: ITemplate) => lastState),
}));

interface IDispatchedAction {
  type: string;
  payload?: unknown;
}

const kickoffField = makeExtraField({ apiName: 'field-user', type: EExtraFieldType.User, isRequired: false });

const makeTemplate = (overrides: Partial<ITemplateClient> = {}): ITemplateClient => ({
  ...initialTemplate.data,
  id: 7,
  kickoff: makeKickoffClient({ fields: [kickoffField] }),
  ...overrides,
});

const makeValidationError = (snapshotSource: unknown): ITemplateValidationError => ({
  apiName: 'field-user',
  message: 'User field must be required',
  target: { taskUuid: null, section: null, elementApiName: 'field-user' },
  entitySnapshot: getValidationErrorEntitySnapshot(snapshotSource),
});

const runSave = async (
  template: ITemplateClient,
  validationErrors: ITemplateValidationError[] = [],
  options?: {
    editedTemplate: ITemplateClient;
    error?: unknown;
    resolvedTemplate?: ITemplateClient;
  },
) => {
  const dispatched: IDispatchedAction[] = [];
  const channel = stdChannel();
  const state = {
    authUser: { account: { isSubscribed: false, billingPlan: ESubscriptionPlan.Free } },
    accounts: { users: [] },
    template: { data: template },
    templateValidation: { errors: validationErrors, batchId: 1, focusTarget: null },
  };

  if (options) {
    (updateTemplate as jest.Mock).mockImplementation(() => {
      state.template.data = options.editedTemplate;

      return options.error !== undefined ? Promise.reject(options.error) : Promise.resolve(options.resolvedTemplate);
    });
  }

  function* wrapper() {
    yield call(watchSaveTemplate);
  }

  const saga = runSaga(
    { channel, dispatch: (action: IDispatchedAction) => dispatched.push(action), getState: () => state },
    wrapper,
  );
  channel.put({ type: ETemplateActions.Save, payload: {} });
  await new Promise((resolve) => setTimeout(resolve, 50));
  saga.cancel();

  return dispatched;
};

const apiError = (apiName: string) => ({
  status: 400,
  data: {
    code: 'validation_error',
    message: 'User field must be required',
    details: { api_name: apiName, reason: 'User field must be required' },
  },
});

describe('fetchSaveTemplate validation errors', () => {
  beforeEach(() => {
    jest.clearAllMocks();
    (checkSomeRouteIsActive as jest.Mock).mockReturnValue(true);
  });

  it('stores a located validation error instead of showing the toast', async () => {
    (updateTemplate as jest.Mock).mockRejectedValue(apiError('field-user'));

    const dispatched = await runSave(makeTemplate({ isActive: true }));

    const stored = dispatched.find((action) => action.type === setTemplateValidationErrors.type);
    expect(stored?.payload).toEqual([
      expect.objectContaining({
        apiName: 'field-user',
        message: 'User field must be required',
        target: { taskUuid: null, section: null, elementApiName: 'field-user' },
        entitySnapshot: getValidationErrorEntitySnapshot(kickoffField),
      }),
    ]);
    expect(NotificationManager.notifyApiError).not.toHaveBeenCalled();
  });

  it('preserves still-valid unrelated inline errors and replaces stale or same-element ones on save error', async () => {
    const otherField = makeExtraField({ apiName: 'field-other', type: EExtraFieldType.String, name: '' });
    const fixedField = makeExtraField({ apiName: 'field-fixed', type: EExtraFieldType.String, name: 'Fixed' });
    const template = makeTemplate({
      isActive: true,
      kickoff: makeKickoffClient({ fields: [kickoffField, otherField, fixedField] }),
    });
    const unrelatedError: ITemplateValidationError = {
      apiName: 'field-other',
      message: 'validation.kickoff-field-empty',
      target: { taskUuid: null, section: null, elementApiName: 'field-other' },
      entitySnapshot: getValidationErrorEntitySnapshot(otherField),
    };
    const staleError: ITemplateValidationError = {
      apiName: 'field-fixed',
      message: 'validation.kickoff-field-empty',
      target: { taskUuid: null, section: null, elementApiName: 'field-fixed' },
      entitySnapshot: getValidationErrorEntitySnapshot({ ...fixedField, name: '' }),
    };
    const previousSameElementError = makeValidationError(kickoffField);
    (updateTemplate as jest.Mock).mockRejectedValue(apiError('field-user'));

    const dispatched = await runSave(template, [unrelatedError, staleError, previousSameElementError]);

    const stored = dispatched.find((action) => action.type === setTemplateValidationErrors.type);
    expect(stored?.payload).toEqual([
      expect.objectContaining({
        apiName: 'field-user',
        message: 'User field must be required',
      }),
      unrelatedError,
    ]);
  });

  it('uses the current editing template taskUuid for new and preserved errors when reloaded in flight', async () => {
    const submittedTask = makeTemplateTaskClient({
      uuid: 'submitted-uuid',
      apiName: 'task-1',
      name: 'Step 1',
      rawPerformers: [],
    });
    const reloadedTask = { ...submittedTask, uuid: 'reloaded-uuid' };
    const existingPerformersError: ITemplateValidationError = {
      apiName: 'task-1',
      message: 'validation.task-performers-empty',
      target: { taskUuid: 'submitted-uuid', section: ETaskFormParts.AssignPerformers, elementApiName: 'task-1' },
      entitySnapshot: getValidationErrorEntitySnapshot(submittedTask.rawPerformers),
    };

    const dispatched = await runSave(
      makeTemplate({ isActive: true, tasks: [submittedTask] }),
      [existingPerformersError],
      {
        editedTemplate: makeTemplate({ isActive: false, tasks: [reloadedTask] }),
        error: apiError('task-1'),
      },
    );

    const stored = dispatched.find((action) => action.type === setTemplateValidationErrors.type);
    expect(stored?.payload).toEqual([
      expect.objectContaining({
        apiName: 'task-1',
        target: { taskUuid: 'reloaded-uuid', section: null, elementApiName: 'task-1' },
      }),
      expect.objectContaining({
        apiName: 'task-1',
        target: { taskUuid: 'reloaded-uuid', section: ETaskFormParts.AssignPerformers, elementApiName: 'task-1' },
      }),
    ]);
  });

  it('shows the toast instead of an inline error when the element was corrected during the request', async () => {
    const correctedTemplate = makeTemplate({
      kickoff: makeKickoffClient({ fields: [{ ...kickoffField, isRequired: true }] }),
    });

    const dispatched = await runSave(makeTemplate({ isActive: true }), [], {
      editedTemplate: correctedTemplate,
      error: apiError('field-user'),
    });

    expect(dispatched.map((action) => action.type)).not.toContain(setTemplateValidationErrors.type);
    expect(NotificationManager.notifyApiError).toHaveBeenCalledWith(
      expect.anything(),
      expect.objectContaining({ title: 'template.save-failed' }),
    );
  });

  it.each([8, undefined])(
    'keeps existing errors when a failed save belongs to another template (current id: %s)',
    async (id) => {
      const dispatched = await runSave(makeTemplate({ isActive: true }), [makeValidationError(kickoffField)], {
        editedTemplate: makeTemplate({ id }),
        error: apiError('field-user'),
      });

      expect(dispatched.map((action) => action.type)).not.toContain(setTemplateValidationErrors.type);
      expect(dispatched.map((action) => action.type)).not.toContain(removeTemplateValidationErrors.type);
      expect(dispatched.map((action) => action.type)).not.toContain(clearTemplateValidationErrors.type);
      expect(NotificationManager.notifyApiError).toHaveBeenCalledWith(
        expect.anything(),
        expect.objectContaining({ title: 'template.save-failed' }),
      );
    },
  );

  it('shows the toast and keeps inline errors when the api_name is not in the template', async () => {
    (updateTemplate as jest.Mock).mockRejectedValue(apiError('owner-1'));

    const dispatched = await runSave(makeTemplate({ isActive: true }), [makeValidationError(kickoffField)]);

    expect(dispatched.map((action) => action.type)).not.toContain(clearTemplateValidationErrors.type);
    expect(dispatched.map((action) => action.type)).not.toContain(setTemplateValidationErrors.type);
    expect(NotificationManager.notifyApiError).toHaveBeenCalledWith(
      expect.anything(),
      expect.objectContaining({ title: 'template.save-failed', message: 'User field must be required' }),
    );
  });

  it('keeps the error after a draft save when the element did not change', async () => {
    const template = makeTemplate();
    (updateTemplate as jest.Mock).mockResolvedValue(template);

    const dispatched = await runSave(template, [makeValidationError(kickoffField)]);

    expect(dispatched.map((action) => action.type)).not.toContain(removeTemplateValidationErrors.type);
    expect(dispatched).not.toContainEqual(clearTemplateValidationErrors());
  });

  it('clears the error after a draft save when the element changed', async () => {
    const template = makeTemplate();
    (updateTemplate as jest.Mock).mockResolvedValue(template);

    const dispatched = await runSave(template, [makeValidationError({ ...kickoffField, name: 'Old name' })]);

    expect(dispatched).toContainEqual(removeTemplateValidationErrors([{ apiName: 'field-user', section: null }]));
  });

  it('keeps a still-current performers error when a task-level error sharing task apiName is fixed', async () => {
    const previousTask = makeTemplateTaskClient({
      uuid: 'task-uuid-1',
      apiName: 'task-1',
      name: 'Old name',
      rawPerformers: [],
    });
    const updatedTask = { ...previousTask, name: 'Updated name' };
    const template = makeTemplate({ tasks: [updatedTask] });
    const taskNameError: ITemplateValidationError = {
      apiName: 'task-1',
      message: 'Task name is invalid',
      target: { taskUuid: 'task-uuid-1', section: null, elementApiName: 'task-1' },
      entitySnapshot: getValidationErrorEntitySnapshot({
        name: previousTask.name,
        description: previousTask.description,
        delay: previousTask.delay,
        rawPerformers: previousTask.rawPerformers,
        revertTask: previousTask.revertTask,
        conditions: previousTask.conditions,
      }),
    };
    const performersError: ITemplateValidationError = {
      apiName: 'task-1',
      message: 'validation.task-performers-empty',
      target: { taskUuid: 'task-uuid-1', section: ETaskFormParts.AssignPerformers, elementApiName: 'task-1' },
      entitySnapshot: getValidationErrorEntitySnapshot(previousTask.rawPerformers),
    };
    (updateTemplate as jest.Mock).mockResolvedValue(template);

    const dispatched = await runSave(template, [taskNameError, performersError]);
    const removeAction = dispatched.find((action) => action.type === removeTemplateValidationErrors.type);
    expect(removeAction).toBeDefined();

    const nextState = templateValidationReducer(
      { errors: [taskNameError, performersError], batchId: 1, focusTarget: null },
      removeAction as ReturnType<typeof removeTemplateValidationErrors>,
    );
    expect(nextState.errors).toEqual([performersError]);
  });

  it('clears the error after the template is saved as active', async () => {
    const template = makeTemplate({ isActive: true });
    (updateTemplate as jest.Mock).mockResolvedValue(template);

    const dispatched = await runSave(template, [makeValidationError(kickoffField)]);

    expect(dispatched).toContainEqual(clearTemplateValidationErrors());
  });

  it('keeps the errors when the client marks the template active but the server saved a draft', async () => {
    (updateTemplate as jest.Mock).mockResolvedValue(makeTemplate({ isActive: false }));

    const dispatched = await runSave(makeTemplate({ isActive: true }), [makeValidationError(kickoffField)]);

    expect(dispatched).not.toContainEqual(clearTemplateValidationErrors());
  });

  it.each([8, undefined])(
    'keeps existing errors when a successful active save belongs to another template (current id: %s)',
    async (id) => {
      const submittedTemplate = makeTemplate({ isActive: true });
      const otherTemplate = makeTemplate({ id, isActive: false });

      const dispatched = await runSave(submittedTemplate, [makeValidationError(kickoffField)], {
        editedTemplate: otherTemplate,
        resolvedTemplate: submittedTemplate,
      });

      expect(dispatched.map((action) => action.type)).not.toContain(clearTemplateValidationErrors.type);
      expect(dispatched.map((action) => action.type)).not.toContain(removeTemplateValidationErrors.type);
    },
  );

  it('keeps existing errors when a successful draft save belongs to another template', async () => {
    const submittedTemplate = makeTemplate({ id: 7, isActive: false });
    const otherFieldset = makeFieldsetBindingClient({ apiNameBinding: 'fieldset-other', title: '' });
    const otherTemplate = makeTemplate({
      id: 8,
      isActive: false,
      kickoff: makeKickoffClient({ fieldsets: [otherFieldset] }),
    });
    const otherError: ITemplateValidationError = {
      apiName: 'fieldset-other',
      message: 'validation.fieldset-title-empty',
      target: { taskUuid: null, section: null, elementApiName: 'fieldset-other' },
      entitySnapshot: getValidationErrorEntitySnapshot(otherFieldset),
    };

    const dispatched = await runSave(submittedTemplate, [otherError], {
      editedTemplate: otherTemplate,
      resolvedTemplate: submittedTemplate,
    });

    expect(dispatched.map((action) => action.type)).not.toContain(clearTemplateValidationErrors.type);
    expect(dispatched.map((action) => action.type)).not.toContain(removeTemplateValidationErrors.type);
  });
});
