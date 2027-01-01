import { setupServer } from 'msw/node';
import { authHandlers } from '../mocks/handlers/auth';
import { projectHandlers } from '../mocks/handlers/projects';
import { similarityHandlers } from '../mocks/handlers/similarity';

export const server = setupServer(...authHandlers, ...projectHandlers, ...similarityHandlers);
