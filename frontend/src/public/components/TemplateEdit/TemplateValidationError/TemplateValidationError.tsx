import React, { useEffect, useRef } from 'react';
import { useIntl } from 'react-intl';
import { useDispatch, useSelector } from 'react-redux';

import {
  getTemplateValidationBatchId,
  getTemplateValidationErrors,
  getTemplateValidationFocusTarget,
} from '../../../redux/selectors/templateValidation';
import { clearTemplateValidationFocus } from '../../../redux/templateValidation/slice';
import type { ITemplateValidationErrorProps } from './types';

import styles from './TemplateValidationError.css';

export function TemplateValidationError({
  apiNames,
  section,
  shouldScrollOnFocus = true,
}: ITemplateValidationErrorProps) {
  const { messages, formatMessage } = useIntl();
  const dispatch = useDispatch();
  const validationErrors = useSelector(getTemplateValidationErrors);
  const batchId = useSelector(getTemplateValidationBatchId);
  const focusTarget = useSelector(getTemplateValidationFocusTarget);
  const errorRef = useRef<HTMLParagraphElement>(null);

  const validationError = validationErrors.find(
    ({ target }) => apiNames.includes(target.elementApiName) && (section === undefined || target.section === section),
  );
  const isFocused =
    shouldScrollOnFocus &&
    Boolean(validationError) &&
    validationError?.target.elementApiName === focusTarget?.elementApiName &&
    validationError?.target.section === focusTarget?.section;

  useEffect(() => {
    if (!isFocused) return;

    errorRef.current?.scrollIntoView({ behavior: 'smooth', block: 'center' });
    dispatch(clearTemplateValidationFocus());
  }, [isFocused, batchId, dispatch]);

  if (!validationError) return null;

  return (
    <p ref={errorRef} role="alert" className={styles['error']}>
      {messages[validationError.message] ? formatMessage({ id: validationError.message }) : validationError.message}
    </p>
  );
}
