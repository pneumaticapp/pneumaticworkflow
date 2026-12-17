import reducer, {
  clearTemplateValidationErrors,
  initialState,
  removeTemplateValidationErrors,
  setTemplateValidationErrors,
} from '../slice';
import { ETemplateActions } from '../../template/actions';
import { ETaskFormParts } from '../../../components/TemplateEdit/types';
import type { ITemplateValidationError } from '../types';

const makeError = (apiName: string, section: ETaskFormParts | null = null): ITemplateValidationError => ({
  apiName,
  message: 'Fill in the condition',
  target: { taskUuid: 'task-uuid', section, elementApiName: apiName },
  entitySnapshot: '{}',
});

describe('templateValidation slice', () => {
  it('starts a new batch focused on the first error', () => {
    const state = reducer(initialState, setTemplateValidationErrors([makeError('a'), makeError('b')]));

    expect(state.errors.map(({ apiName }) => apiName)).toEqual(['a', 'b']);
    expect(state.batchId).toBe(1);
    expect(state.focusTarget).toEqual({ taskUuid: 'task-uuid', section: null, elementApiName: 'a' });
  });

  it('removes fixed errors by apiName and section without starting a new batch and clears dangling focusTarget', () => {
    const withErrors = reducer(
      initialState,
      setTemplateValidationErrors([makeError('a'), makeError('a', ETaskFormParts.AssignPerformers), makeError('b')]),
    );
    const afterRemovingNonFocused = reducer(
      withErrors,
      removeTemplateValidationErrors([{ apiName: 'b', section: null }]),
    );
    expect(afterRemovingNonFocused.focusTarget).toEqual({ taskUuid: 'task-uuid', section: null, elementApiName: 'a' });

    const state = reducer(withErrors, removeTemplateValidationErrors([{ apiName: 'a', section: null }]));

    expect(state.errors.map(({ apiName, target }) => `${apiName}:${target.section}`)).toEqual([
      `a:${ETaskFormParts.AssignPerformers}`,
      'b:null',
    ]);
    expect(state.batchId).toBe(1);
    expect(state.focusTarget).toBeNull();
  });

  it('clears errors explicitly and when the template store is reset', () => {
    const withErrors = reducer(initialState, setTemplateValidationErrors([makeError('a')]));

    expect(reducer(withErrors, clearTemplateValidationErrors())).toMatchObject({
      errors: [],
      focusTarget: null,
    });
    expect(reducer(withErrors, { type: ETemplateActions.ResetTemplateStore })).toMatchObject({
      errors: [],
      focusTarget: null,
    });
  });
});
