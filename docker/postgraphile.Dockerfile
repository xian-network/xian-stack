   # Use the official Node.js image.
   FROM node:20

   # Create and change to the app directory.
   WORKDIR /usr/src/app

   # Install PostGraphile globally.
   # Pinned to PostGraphile v4: v5 needs Node >= 22 and has a different CLI and plugin
   # system than the flags used in docker-compose-core-bds.yml.
   RUN npm install -g postgraphile@4.14.1 postgraphile-plugin-connection-filter@2.3.0
   RUN npm install -g @graphile/pg-aggregates@0.1.1

   # Expose the port PostGraphile will run on.
   EXPOSE 5000