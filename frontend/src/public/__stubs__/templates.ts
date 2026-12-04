import type { ITaskCommentItem } from '../types/workflow';
import type { ITemplateClient, ITemplateListItem } from '../types/template';
import { getEmptyKickoff } from '../utils/template';

export const templatesList: ITemplateListItem[] = [
  {
    id: 1,
    name: 'Intelligence additional customer information',
    tasksCount: 3,
    performersCount: 1,
    owners: [],
    kickoff: null,
    isActive: true,
    isPublic: false,
    isEditable: true,
  },
  {
    id: 2,
    name: 'Onboarding new employee',
    tasksCount: 7,
    performersCount: 3,
    owners: [],
    kickoff: null,
    isActive: true,
    isPublic: false,
    isEditable: true,
  },
  {
    id: 3,
    name: 'Reporting to all employees at the same time',
    tasksCount: 3,
    performersCount: 4,
    owners: [],
    kickoff: null,
    isActive: true,
    isPublic: false,
    isEditable: true,
  },
  {
    id: 4,
    name: 'Onboarding new client',
    tasksCount: 7,
    performersCount: 1,
    owners: [],
    kickoff: null,
    isActive: true,
    isPublic: false,
    isEditable: true,
  },
  {
    id: 5,
    name: 'Request for an employee to purchase new equipment',
    tasksCount: 3,
    performersCount: 2,
    owners: [],
    kickoff: null,
    isActive: true,
    isPublic: false,
    isEditable: true,
  },
  {
    id: 6,
    name: 'Create new blank process',
    tasksCount: 0,
    performersCount: 2,
    owners: [],
    kickoff: null,
    isActive: true,
    isPublic: false,
    isEditable: true,
  },
];

const DEFAULT_TEMPLATE: ITemplateClient = {
  id: 1,
  name: 'Customer study process',
  description: '',
  finalizable: true,
  completionNotification: false,
  reminderNotification: false,
  starterCanDelete: false,
  isActive: true,
  owners: [],
  tasks: [],
  kickoff: getEmptyKickoff(),
  dateUpdated: '2020-11-18T07:05:56.518930Z',
  updatedBy: 2,
  isPublic: false,
  publicUrl: null,
  publicSuccessUrl: null,
  isEmbedded: false,
  embedUrl: null,
  wfNameTemplate: null,
  tasksCount: 1,
  performersCount: 1,
};

export const mockComments: Array<ITaskCommentItem> = [
  {
    author: {
      id: 1,
    },
    text: 'Nullam id ipsum et libero aliquet aliquet.',
    dateCreated: 'Jul 10, 07:28pm',
    type: 1,
    attachments: [],
  },
  {
    author: {
      id: 2,
    },
    attachments: [],
    text: 'yes',
    dateCreated: 'Jul 9, 01:28pm',
    type: 0,
  },
];

export const getTemplate = (id: string): ITemplateClient => {
  const listItem = templatesList.find((process) => String(process.id) === id);

  return {
    ...DEFAULT_TEMPLATE,
    ...(listItem as unknown as ITemplateClient),
  };
};
