import * as React from 'react';
import { Router } from 'react-router-dom';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import { FieldsetUsageBanner } from '../FieldsetUsageBanner';
import { intlMock } from '../../../../../__stubs__/intlMock';
import { history } from '../../../../../utils/history';
import { DropdownList } from '../../../../UI/DropdownList';

jest.mock('../../../../../utils/history', () => {
  const { createMemoryHistory } = require('history');
  const mockHistory = createMemoryHistory();
  jest.spyOn(mockHistory, 'push');

  return { history: mockHistory };
});

jest.mock('../../../../../utils/routes', () => ({
  getTemplateEditRoute: jest.fn((id: number) => `/templates/edit/${id}`),
}));

jest.mock('../../../../UI', () => ({
  Tooltip: jest.fn(({ children }: { children: React.ReactNode }) => children),
}));

const mockSelectOption = jest.fn();

jest.mock('../../../../UI/DropdownList', () => ({
  DropdownList: jest.fn(
    ({ options }: { options: Array<{ value: string; onClick?: () => void; label: React.ReactNode }> }) =>
      React.createElement(
        'div',
        { 'data-testid': 'dropdown-options' },
        options.map((option) =>
          React.createElement(
            'div',
            {
              key: option.value,
              role: 'option',
              onClick: option.onClick ?? mockSelectOption,
            },
            option.label,
          ),
        ),
      ),
  ),
}));

function requireJestMock(value: unknown, label: string): jest.Mock {
  if (!jest.isMockFunction(value)) {
    throw new Error(`${label} is not a jest.Mock`);
  }
  return value;
}

const formatMsg = (id: string, values?: Record<string, string | number>) => intlMock.formatMessage({ id }, values);

type TDropdownOption = {
  value: string;
  onClick?: () => void;
  label: React.ReactNode;
};

const renderBanner = (usage: Array<{ id: number; name: string }>) =>
  render(
    <Router history={history}>
      <FieldsetUsageBanner usage={usage} />
    </Router>,
  );

const getDropdownOptions = (): TDropdownOption[] => {
  const mock = requireJestMock(DropdownList, 'DropdownList');
  if (mock.mock.calls.length === 0) {
    throw new Error('DropdownList was not rendered');
  }
  return mock.mock.calls[0][0].options as TDropdownOption[];
};

describe('FieldsetUsageBanner', () => {
  beforeEach(() => {
    jest.clearAllMocks();
  });

  describe('when usage is empty', () => {
    it('renders not-linked text', () => {
      renderBanner([]);

      expect(screen.getByText(formatMsg('fieldsets.usage.not-linked'))).toBeInTheDocument();
    });

    it('does not render DropdownList', () => {
      renderBanner([]);

      expect(DropdownList).not.toHaveBeenCalled();
    });
  });

  describe('when usage contains templates', () => {
    const usage = [
      { id: 5, name: 'Template Alpha' },
      { id: 12, name: 'Template Beta' },
    ];

    it('renders linked text with template count', () => {
      renderBanner(usage);

      expect(screen.getByText(formatMsg('fieldsets.usage.linked', { count: 2 }))).toBeInTheDocument();
    });

    it('passes options with template names to DropdownList', () => {
      renderBanner(usage);

      const options = getDropdownOptions();

      expect(options).toEqual(
        expect.arrayContaining([
          expect.objectContaining({ value: 'Template Alpha' }),
          expect.objectContaining({ value: 'Template Beta' }),
        ]),
      );
      expect(options).toHaveLength(2);
    });

    describe('template link navigation in dropdown', () => {
      it('navigates on regular click without triggering dropdown option handler', () => {
        renderBanner(usage);

        const templateLink = screen.getByRole('link', { name: 'Template Alpha' });
        userEvent.click(templateLink);

        expect(history.push).toHaveBeenCalledTimes(1);
        expect(history.push).toHaveBeenCalledWith('/templates/edit/5');
        expect(mockSelectOption).not.toHaveBeenCalled();
      });

      it('does not navigate current tab or trigger dropdown option handler on Ctrl or Cmd click', () => {
        renderBanner(usage);

        const templateLink = screen.getByRole('link', { name: 'Template Alpha' });
        expect(templateLink).toHaveAttribute('href', '/templates/edit/5');

        userEvent.click(templateLink, { ctrlKey: true });
        userEvent.click(templateLink, { metaKey: true });

        expect(history.push).not.toHaveBeenCalled();
        expect(mockSelectOption).not.toHaveBeenCalled();
      });
    });
  });
});
