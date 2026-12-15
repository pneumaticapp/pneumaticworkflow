import {
  createEmptyFieldRule,
  createEmptyFieldRuleGroupOr,
  createEmptyFieldRuleSet,
  isFieldRulesetValid,
} from '../utils';

import { EFieldRuleType, EFieldRuleOperator, IFieldRuleSet } from '../../../../../types/fieldset';

const makeValidRuleset = (overrides: Partial<IFieldRuleSet> = {}): IFieldRuleSet => ({
  apiName: 'rs-1',
  name: 'Test Rule',
  type: EFieldRuleType.Validator,
  message: null,
  order: 0,
  groupsOr: [
    {
      apiName: 'or-1',
      groupsAnd: [
        {
          apiName: 'and-1',
          operator: EFieldRuleOperator.Equal,
          value: '100',
        },
      ],
    },
  ],
  ...overrides,
});

describe('FieldRuleModal utils', () => {
  describe('createEmptyFieldRule', () => {
    it('creates a validator rule without field property', () => {
      const rule = createEmptyFieldRule();

      expect(rule.apiName).toBeTruthy();
      expect(rule.operator).toBeNull();
      expect(rule.value).toBe('');
      expect('field' in rule).toBe(false);
    });
  });

  describe('createEmptyFieldRuleGroupOr', () => {
    it('creates an OR group with a single empty rule inside', () => {
      const groupOr = createEmptyFieldRuleGroupOr();

      expect(groupOr.apiName).toBeTruthy();
      expect(groupOr.groupsAnd).toHaveLength(1);
    });
  });

  describe('createEmptyFieldRuleSet', () => {
    it('creates a Validator ruleset with empty string message', () => {
      const ruleSet = createEmptyFieldRuleSet(EFieldRuleType.Validator);

      expect(ruleSet.type).toBe(EFieldRuleType.Validator);
      expect(ruleSet.message).toBe('');
      expect(ruleSet.name).toBe('');
      expect(ruleSet.groupsOr).toHaveLength(1);
    });

    it('creates a Show ruleset with null message', () => {
      const ruleSet = createEmptyFieldRuleSet(EFieldRuleType.Show);

      expect(ruleSet.type).toBe(EFieldRuleType.Show);
      expect(ruleSet.message).toBeNull();
    });
  });

  describe('isFieldRulesetValid', () => {
    it('returns false when name is empty', () => {
      const ruleset = makeValidRuleset({ name: '' });

      expect(isFieldRulesetValid(ruleset)).toBe(false);
    });

    it('returns false when name contains only whitespace', () => {
      const ruleset = makeValidRuleset({ name: '   ' });

      expect(isFieldRulesetValid(ruleset)).toBe(false);
    });

    it('returns false when there are no rules', () => {
      const ruleset = makeValidRuleset({
        groupsOr: [{ apiName: 'or-1', groupsAnd: [] }],
      });

      expect(isFieldRulesetValid(ruleset)).toBe(false);
    });

    it('returns false when validator rule has empty value', () => {
      const ruleset = makeValidRuleset({
        type: EFieldRuleType.Validator,
        groupsOr: [
          {
            apiName: 'or-1',
            groupsAnd: [
              {
                apiName: 'and-1',
                operator: EFieldRuleOperator.Equal,
                value: '',
              },
            ],
          },
        ],
      });

      expect(isFieldRulesetValid(ruleset)).toBe(false);
    });

    it('returns true when validator rule has a filled value', () => {
      const ruleset = makeValidRuleset({
        type: EFieldRuleType.Validator,
      });

      expect(isFieldRulesetValid(ruleset)).toBe(true);
    });

    it('returns false when show rule has no field selected', () => {
      const ruleset = makeValidRuleset({
        type: EFieldRuleType.Show,
        groupsOr: [
          {
            apiName: 'or-1',
            groupsAnd: [
              {
                apiName: 'and-1',
                field: '',
                operator: EFieldRuleOperator.Equal,
                value: 'test',
              },
            ],
          },
        ],
      });

      expect(isFieldRulesetValid(ruleset)).toBe(false);
    });

    it('returns false when show rule has empty value for a non-File field', () => {
      const ruleset = makeValidRuleset({
        type: EFieldRuleType.Show,
        groupsOr: [
          {
            apiName: 'or-1',
            groupsAnd: [
              {
                apiName: 'and-1',
                field: 'field_1',
                operator: EFieldRuleOperator.Equal,
                value: '',
              },
            ],
          },
        ],
      });

      expect(isFieldRulesetValid(ruleset)).toBe(false);
    });

    it('returns true when show rule has empty value for an operator without value (exist/not_exist)', () => {
      const ruleset = makeValidRuleset({
        type: EFieldRuleType.Show,
        groupsOr: [
          {
            apiName: 'or-1',
            groupsAnd: [
              {
                apiName: 'and-1',
                field: 'field_1',
                operator: EFieldRuleOperator.Exist,
                value: '',
              },
            ],
          },
        ],
      });

      expect(isFieldRulesetValid(ruleset)).toBe(true);
    });
  });
});
