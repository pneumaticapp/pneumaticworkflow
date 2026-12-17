import { useCallback, useState } from 'react';
import { useIntl } from 'react-intl';
import { useDispatch } from 'react-redux';

import type { ITemplateClient } from '../types/template';
import type { TPatchTemplatePayload } from '../redux/actions';
import { NotificationManager } from '../components/UI/Notifications';
import type { IInfoWarningProps } from '../components/TemplateEdit/InfoWarningsModal';
import { validateTemplate } from '../components/TemplateEdit/utils/validateTemplate';
import { collectTemplateValidationErrors } from '../components/TemplateEdit/utils/collectTemplateValidationErrors';
import { setTemplateValidationErrors } from '../redux/templateValidation/slice';
import { isArrayWithItems } from '../utils/helpers';
import { history } from '../utils/history';

export type TInfoWarningRenderer = (props: IInfoWarningProps) => JSX.Element;

export interface IUseTemplateActivationOptions {
  template: ITemplateClient;
  accessConditions: boolean;
  patchTemplate(payload: TPatchTemplatePayload): void;
}

export interface ITemplateActivation {
  isActivating: boolean;
  infoWarnings: TInfoWarningRenderer[];
  isInfoWarningsOpen: boolean;
  closeInfoWarnings(): void;
  setTemplateActive(isActive: boolean, redirectUrl?: string): void;
}

export function useTemplateActivation({
  template,
  accessConditions,
  patchTemplate,
}: IUseTemplateActivationOptions): ITemplateActivation {
  const intl = useIntl();
  const dispatch = useDispatch();
  const [isActivating, setIsActivating] = useState(false);
  const [infoWarnings, setInfoWarnings] = useState<TInfoWarningRenderer[]>([]);
  const [isInfoWarningsOpen, setIsInfoWarningsOpen] = useState(false);

  const closeInfoWarnings = useCallback((): void => {
    setIsInfoWarningsOpen(false);
  }, []);

  const setTemplateActive = useCallback(
    (isActive: boolean, redirectUrl?: string): void => {
      if (!isActive) {
        patchTemplate({ changedFields: { isActive: false } });

        return;
      }

      const { commonWarnings, infoWarnings: nextInfoWarnings } = validateTemplate(template, accessConditions, intl);

      if (isArrayWithItems(nextInfoWarnings)) {
        setInfoWarnings(nextInfoWarnings);
        setIsInfoWarningsOpen(true);

        return;
      }

      const { errors: validationErrors, unlinkedMessageIds } = collectTemplateValidationErrors(template);
      const warnings = [...commonWarnings, ...unlinkedMessageIds.map((id) => intl.formatMessage({ id }))];
      warnings.forEach((message) => NotificationManager.warning({ message }));

      if (isArrayWithItems(validationErrors)) {
        dispatch(setTemplateValidationErrors(validationErrors));
      }

      if (isArrayWithItems(warnings) || isArrayWithItems(validationErrors)) {
        return;
      }

      setIsActivating(true);

      patchTemplate({
        changedFields: { isActive: true },
        onSuccess: () => {
          setIsActivating(false);

          if (redirectUrl) {
            history.push(redirectUrl);
          }
        },
        onFailed: () => {
          setIsActivating(false);
        },
      });
    },
    [accessConditions, dispatch, intl, patchTemplate, template],
  );

  return { isActivating, infoWarnings, isInfoWarningsOpen, closeInfoWarnings, setTemplateActive };
}
