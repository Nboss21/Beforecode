import { setupWorker } from 'msw/browser';
import { authHandlers } from './handlers/auth';
import { projectHandlers } from './handlers/projects';
import { similarityHandlers } from './handlers/similarity';

export const worker = setupWorker(...authHandlers, ...projectHandlers, ...similarityHandlers);
